# Changelog

All notable changes to Caura are documented in this file. Format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Releases are produced by [release-please](https://github.com/googleapis/release-please-action)
from [Conventional Commits](https://www.conventionalcommits.org/).

Only the most recent releases are listed below. Every release, including those
no longer shown here, is published with its full notes at
[github.com/caura-ai/caura/releases](https://github.com/caura-ai/caura/releases).

## [3.57.3](https://github.com/caura-ai/caura/compare/backend-v3.57.2...backend-v3.57.3) (2026-12-26)


### Dependencies

* Bump the "weekly" group with 9 updates across multiple ecosystems ([#2606](https://github.com/caura-ai/caura/issues/2606)) ([b2e3b6c](https://github.com/caura-ai/caura/commit/b2e3b6c2a749763531a730c26573a4a4389957d3))


### Code Refactoring

* **core-api:** make SearchProfileUpdate a class for mypy 2.5 ([#2607](https://github.com/caura-ai/caura/issues/2607)) ([3d8cb9c](https://github.com/caura-ai/caura/commit/3d8cb9c3358a20f2fbeb6ed0fe5d0ebc7d27c47d))

## [3.57.2](https://github.com/caura-ai/caura/compare/backend-v3.57.1...backend-v3.57.2) (2026-12-26)


### Dependencies

* require mcp 2.4.0 and refresh the tool-list baseline ([#2604](https://github.com/caura-ai/caura/issues/2604)) ([72bcd57](https://github.com/caura-ai/caura/commit/72bcd578fbbc25c4d0fb25d63ca5f3e2d1011a47))

## [3.57.1](https://github.com/caura-ai/caura/compare/backend-v3.57.0...backend-v3.57.1) (2026-12-14)


### Dependencies

* Bump the "weekly" group with 5 updates across multiple ecosystems ([#2596](https://github.com/caura-ai/caura/issues/2596)) ([af2720d](https://github.com/caura-ai/caura/commit/af2720d12525949e6f8b93b62edb736c4f74267e))

## [3.57.0](https://github.com/caura-ai/caura/compare/backend-v3.56.13...backend-v3.57.0) (2026-12-10)


### Features

* graph ontology, and a Neo4j graph beside Postgres ([#2582](https://github.com/caura-ai/caura/issues/2582)) ([3552659](https://github.com/caura-ai/caura/commit/3552659b10689c328134e9ccc4f8f2bb72bc8487))


### Dependencies

* Bump the "weekly" group with 5 updates across multiple ecosystems ([#2591](https://github.com/caura-ai/caura/issues/2591)) ([002f1cf](https://github.com/caura-ai/caura/commit/002f1cf5b56d9b33097950977338a823d7ffa04d))


### Code Refactoring

* **core-api:** build the collaboration-bus headers in one place ([#2577](https://github.com/caura-ai/caura/issues/2577)) ([639ab17](https://github.com/caura-ai/caura/commit/639ab17af2c66416506c485fec78630dd82b52e9))
* **core-api:** remove six unused definitions ([#2575](https://github.com/caura-ai/caura/issues/2575)) ([a6b219a](https://github.com/caura-ai/caura/commit/a6b219ab0e13a66d8b5a1b2dd1a10303d13cadbf))
* **core-api:** share one require_tenant for STM and skills inbox ([#2576](https://github.com/caura-ai/caura/issues/2576)) ([a8a6c79](https://github.com/caura-ai/caura/commit/a8a6c7933733fd788072017a83f6be16959ebd91))
* declare the storage shared secret once for all three services ([#2579](https://github.com/caura-ai/caura/issues/2579)) ([f659307](https://github.com/caura-ai/caura/commit/f659307c5679bb0f6f2b6d84ce4b484fe6718a57))
* share one Cloud Run ID-token client between core-api and core-worker ([#2578](https://github.com/caura-ai/caura/issues/2578)) ([deffb12](https://github.com/caura-ai/caura/commit/deffb126d4351c78cb2877c109840f9073fb462a))

## [3.56.13](https://github.com/caura-ai/caura/compare/backend-v3.56.12...backend-v3.56.13) (2026-12-08)


### Bug Fixes

* **deps:** make the root requirements.txt installable again ([#2570](https://github.com/caura-ai/caura/issues/2570)) ([f8d7d7c](https://github.com/caura-ai/caura/commit/f8d7d7ce9346ca9e156a551d7b9f15feed4479bb))

## [3.56.12](https://github.com/caura-ai/caura/compare/backend-v3.56.11...backend-v3.56.12) (2026-12-07)


### Dependencies

* **actions:** bump the actions group with 2 updates ([#2557](https://github.com/caura-ai/caura/issues/2557)) ([081981b](https://github.com/caura-ai/caura/commit/081981bafe8bf493b2fc6465ad362265e84f8181))
* update httpx2 requirement from &lt;3,&gt;=2.16.0 to &gt;=2.17.1,&lt;3 ([#2555](https://github.com/caura-ai/caura/issues/2555)) ([aaf092d](https://github.com/caura-ai/caura/commit/aaf092d1e60bae3f8858bfb6662dd72801cf36b4))
* update pyotp requirement from &gt;=2.12.1 to &gt;=2.12.4 ([#2554](https://github.com/caura-ai/caura/issues/2554)) ([f1d8d96](https://github.com/caura-ai/caura/commit/f1d8d966fe6dafaae05b97f263aa0a194df9050b))
* update uvicorn requirement from &lt;1,&gt;=0.54.0 to &gt;=0.55.0,&lt;1 ([#2553](https://github.com/caura-ai/caura/issues/2553)) ([b8abd25](https://github.com/caura-ai/caura/commit/b8abd25fcf247bc33f4ea95dc78006d05cf5f0f4))

## [3.56.11](https://github.com/caura-ai/caura/compare/backend-v3.56.10...backend-v3.56.11) (2026-12-07)


### Bug Fixes

* **background:** remember a full tenant budget instead of asking the writer each attempt ([#2549](https://github.com/caura-ai/caura/issues/2549)) ([e366a41](https://github.com/caura-ai/caura/commit/e366a4182e492e63451d50eefbd8640d83b7d820))
* **background:** save deferred retry references in batches ([#2550](https://github.com/caura-ai/caura/issues/2550)) ([be5451d](https://github.com/caura-ai/caura/commit/be5451dced7a1e26f3348f9eabc0824b94417716))


### Dependencies

* **clients:** bump prettier from 3.10.1 to 3.10.2 in /clients/typescript in the clients-npm-minor-patch group across 1 directory ([#2558](https://github.com/caura-ai/caura/issues/2558)) ([7a8507d](https://github.com/caura-ai/caura/commit/7a8507dc1f62d0eb233be9ff6d206c560c952d95))
* **docker:** bump python from `5e2bdb1` to `5b5fe80` in /core-api ([#2559](https://github.com/caura-ai/caura/issues/2559)) ([829d2d2](https://github.com/caura-ai/caura/commit/829d2d27ee775ca9a93754725930f076dcc7269f))
* **docker:** bump python from `5e2bdb1` to `5b5fe80` in /core-operations ([#2560](https://github.com/caura-ai/caura/issues/2560)) ([00f3b54](https://github.com/caura-ai/caura/commit/00f3b54955e71bdddca044b5e75f4036c85e78c2))
* **docker:** bump python from `5e2bdb1` to `5b5fe80` in /core-storage-api ([#2561](https://github.com/caura-ai/caura/issues/2561)) ([139b563](https://github.com/caura-ai/caura/commit/139b563af7308e7802bd78f4bfd81c9f0826cd99))
* **docker:** bump python from `5e2bdb1` to `5b5fe80` in /core-worker ([#2562](https://github.com/caura-ai/caura/issues/2562)) ([0d57358](https://github.com/caura-ai/caura/commit/0d57358f5785f4bbe27bd1f63e3fbda8726904f0))

## [3.56.10](https://github.com/caura-ai/caura/compare/backend-v3.56.9...backend-v3.56.10) (2026-12-02)


### Bug Fixes

* **core-api:** record every cross-tenant content read in the audit log ([#2546](https://github.com/caura-ai/caura/issues/2546)) ([63e8a97](https://github.com/caura-ai/caura/commit/63e8a97825848bea8d3d74853493e6884053cc66))

## [3.56.9](https://github.com/caura-ai/caura/compare/backend-v3.56.8...backend-v3.56.9) (2026-12-02)


### Bug Fixes

* **background:** stop reporting slow retry saves as lost ([#2544](https://github.com/caura-ai/caura/issues/2544)) ([803d76e](https://github.com/caura-ai/caura/commit/803d76ee6dacbfdf4ab8fc3a7625bb9cfeebe3a6))
* **core-api:** preserve source snapshot chunks in contradiction detection ([#2527](https://github.com/caura-ai/caura/issues/2527)) ([75dbca7](https://github.com/caura-ai/caura/commit/75dbca7ebad43de4e9ab996edd6f371b61b4fb0b))
* **core-api:** retrieve school history for reunion questions ([#2526](https://github.com/caura-ai/caura/issues/2526)) ([3801bc4](https://github.com/caura-ai/caura/commit/3801bc4d0e01675a8bb410902b9d5f8057077a4c))
* **core-storage-api:** the dedup sweep finds a large fleet's neighbours through the vector index ([#2543](https://github.com/caura-ai/caura/issues/2543)) ([9ccee53](https://github.com/caura-ai/caura/commit/9ccee53c5c5cc86afe885e3263d9e63aebeb4f2e))
* **search:** answer a storage timeout with a retryable 503, not a 500 ([#2524](https://github.com/caura-ai/caura/issues/2524)) ([08120e9](https://github.com/caura-ai/caura/commit/08120e9f823c005d4964a014a14fdddeccb6c5a5))
* **search:** let the scored search's tenant scan run in parallel again ([#2523](https://github.com/caura-ai/caura/issues/2523)) ([44a8f16](https://github.com/caura-ai/caura/commit/44a8f16bc34c034111b97d01402b022e77a79fd8))
* the nightly entity merge reaches every entity, through the name index when a type is large ([#2545](https://github.com/caura-ai/caura/issues/2545)) ([971b31a](https://github.com/caura-ai/caura/commit/971b31a4a27b51541eba9d48f97c893795750a98))


### Dependencies

* **actions:** bump the actions group with 2 updates ([#2535](https://github.com/caura-ai/caura/issues/2535)) ([12902f5](https://github.com/caura-ai/caura/commit/12902f5a74cd974a29b7f1d0b11fdedc47aa7dd1))
* **ci:** bump packaging from 26.3 to 26.4 in /.github/legacy-name-ratchet in the legacy-name-ratchet-minor-patch group ([#2542](https://github.com/caura-ai/caura/issues/2542)) ([e04fb40](https://github.com/caura-ai/caura/commit/e04fb40f8ae3f62b3d62b587649a09b7c3d5a314))
* **clients:** bump @types/node from 26.6.6 to 26.6.11 in /clients/typescript in the clients-npm-minor-patch group across 1 directory ([#2536](https://github.com/caura-ai/caura/issues/2536)) ([7d23496](https://github.com/caura-ai/caura/commit/7d234965fcdf2e59773acb15a824d5390433495e))
* **docker:** bump datadog/serverless-init from `b3e42de` to `2071424` in /core-api ([#2537](https://github.com/caura-ai/caura/issues/2537)) ([b55dd3c](https://github.com/caura-ai/caura/commit/b55dd3cb1c7c9c5836a06aed29d598f6c543399e))
* **docker:** bump datadog/serverless-init from `b3e42de` to `2071424` in /core-operations ([#2538](https://github.com/caura-ai/caura/issues/2538)) ([53550aa](https://github.com/caura-ai/caura/commit/53550aa5d50cea3f4449fa4c7d99669f92025b6e))
* **docker:** bump datadog/serverless-init from `b3e42de` to `2071424` in /core-storage-api ([#2539](https://github.com/caura-ai/caura/issues/2539)) ([58f788e](https://github.com/caura-ai/caura/commit/58f788e3ac369d521637c297b7563346513f2e63))
* **docker:** bump datadog/serverless-init from `b3e42de` to `2071424` in /core-worker ([#2541](https://github.com/caura-ai/caura/issues/2541)) ([365f914](https://github.com/caura-ai/caura/commit/365f91409459941d0f5bf4c8b251aaf979b92b45))
* **plugin:** bump @types/node from 26.6.6 to 26.6.11 in /plugin in the npm-minor-patch group ([#2529](https://github.com/caura-ai/caura/issues/2529)) ([118f161](https://github.com/caura-ai/caura/commit/118f161766474bf74e92c92d96c820f6632421e8))
* **release:** bump packaging from 26.3 to 26.4 in /.github/pypi-build in the pypi-build-minor-patch group ([#2540](https://github.com/caura-ai/caura/issues/2540)) ([0681fdf](https://github.com/caura-ai/caura/commit/0681fdfd8a615cfc9e8e5cf62e16163563c8b7f4))
* update google-genai requirement from &gt;=3.3.0 to &gt;=3.6.1 ([#2534](https://github.com/caura-ai/caura/issues/2534)) ([6c93427](https://github.com/caura-ai/caura/commit/6c93427d43d92697e4a218d269897bef4546ffc1))
* update pyotp requirement from &gt;=2.10.0 to &gt;=2.12.1 ([#2533](https://github.com/caura-ai/caura/issues/2533)) ([69a6d97](https://github.com/caura-ai/caura/commit/69a6d971f5100b23c351851994501f52e60a8299))
* update redis requirement from &lt;9,&gt;=8.1.0 to &gt;=8.2.0,&lt;9 ([#2530](https://github.com/caura-ai/caura/issues/2530)) ([1790dcb](https://github.com/caura-ai/caura/commit/1790dcb6eac6ee905d2f27790f09badd48d7e044))

## [3.56.8](https://github.com/caura-ai/caura/compare/backend-v3.56.7...backend-v3.56.8) (2026-11-26)


### Bug Fixes

* **core-api:** rank subscription evidence for count questions ([#2522](https://github.com/caura-ai/caura/issues/2522)) ([716f0f0](https://github.com/caura-ai/caura/commit/716f0f0e9c23dfe5e1b6e6a798a2b057f3146821))
* **fleet:** record who queues fleet commands and require an org admin for educate ([#2516](https://github.com/caura-ai/caura/issues/2516)) ([85519c7](https://github.com/caura-ai/caura/commit/85519c72a04c05dc4c67e45e4e86af9cffea2586))
* **keystones:** purge expired fetch records daily ([#2519](https://github.com/caura-ai/caura/issues/2519)) ([70c3c0f](https://github.com/caura-ai/caura/commit/70c3c0f5395e488a68c56b7f1e48bd49a221dc2d))
* **plugin:** ground personalized advice in recalled memories ([#2521](https://github.com/caura-ai/caura/issues/2521)) ([7c8bbb1](https://github.com/caura-ai/caura/commit/7c8bbb14a1c60bcf6e26f6df44c1be4d4cccb795))

## [3.56.7](https://github.com/caura-ai/caura/compare/backend-v3.56.6...backend-v3.56.7) (2026-11-25)


### Documentation

* **core-api:** describe the public stats endpoint without naming a consumer ([#2517](https://github.com/caura-ai/caura/issues/2517)) ([f232b02](https://github.com/caura-ai/caura/commit/f232b02477187f8e633d8ada1babc03f05bb5ae2))

## [3.56.6](https://github.com/caura-ai/caura/compare/backend-v3.56.5...backend-v3.56.6) (2026-11-25)


### Bug Fixes

* **contradiction:** hold the batch judge's change to the two statements ([#2513](https://github.com/caura-ai/caura/issues/2513)) ([4f439f1](https://github.com/caura-ai/caura/commit/4f439f1ccdf46d6bbdb9f52fb72645b48d260fda))

## [3.56.5](https://github.com/caura-ai/caura/compare/backend-v3.56.4...backend-v3.56.5) (2026-11-24)


### Dependencies

* update pydantic-settings requirement from &lt;3,&gt;=2.16.1 to &gt;=2.16.3,&lt;3 ([#2498](https://github.com/caura-ai/caura/issues/2498)) ([84c6ee0](https://github.com/caura-ai/caura/commit/84c6ee0c7a884206f8a98b1d4fe7c5baf567d91a))

## [3.56.4](https://github.com/caura-ai/caura/compare/backend-v3.56.3...backend-v3.56.4) (2026-11-24)


### Bug Fixes

* **core-storage-api:** retry a dropped connect once even when it failed slowly ([#2510](https://github.com/caura-ai/caura/issues/2510)) ([1a98f60](https://github.com/caura-ai/caura/commit/1a98f60a0c1e4f15eb02bc09669bb854bba0b7d9))


### Dependencies

* **actions:** bump the actions group with 2 updates ([#2501](https://github.com/caura-ai/caura/issues/2501)) ([0a2d9c4](https://github.com/caura-ai/caura/commit/0a2d9c42cb674482a955bf8e8ad839c9c283a583))
* bump @playwright/test from 1.65.0 to 1.65.1 in the npm-minor-patch group ([#2495](https://github.com/caura-ai/caura/issues/2495)) ([4c82c75](https://github.com/caura-ai/caura/commit/4c82c75f63645d3124ac73a127e1bf3822625136))
* **docker:** bump datadog/serverless-init from `6cb81a6` to `b3e42de` in /core-api ([#2502](https://github.com/caura-ai/caura/issues/2502)) ([83c66fa](https://github.com/caura-ai/caura/commit/83c66fa58920b0d1ee01c189445168eb012bf518))
* **docker:** bump datadog/serverless-init from `6cb81a6` to `b3e42de` in /core-operations ([#2503](https://github.com/caura-ai/caura/issues/2503)) ([80393cf](https://github.com/caura-ai/caura/commit/80393cfd000471954850d38c0aacfe0f6a9f0bb8))
* update fastapi requirement from &lt;1,&gt;=0.162.5 to &gt;=0.165.0,&lt;1 ([#2496](https://github.com/caura-ai/caura/issues/2496)) ([0fb56f6](https://github.com/caura-ai/caura/commit/0fb56f62a348c5b6f4b7522541c2f4863850b903))
* update openai requirement from &lt;4,&gt;=3.46.0 to &gt;=3.57.0,&lt;4 ([#2497](https://github.com/caura-ai/caura/issues/2497)) ([32ca222](https://github.com/caura-ai/caura/commit/32ca2227ba89ede8e4bbf4b403d6a5f3345d104b))
* update pydantic requirement from &lt;3,&gt;=2.14.3 to &gt;=2.14.4,&lt;3 ([#2500](https://github.com/caura-ai/caura/issues/2500)) ([9f59c39](https://github.com/caura-ai/caura/commit/9f59c399d5748bcf3229e8b605768b11bc605a2e))
* update sqlalchemy requirement from &lt;2.2,&gt;=2.1.8 to &gt;=2.1.9,&lt;2.2 ([#2499](https://github.com/caura-ai/caura/issues/2499)) ([81aba83](https://github.com/caura-ai/caura/commit/81aba83bf1b52c1b810d94557a5fa70620e23c2c))

## [3.56.3](https://github.com/caura-ai/caura/compare/backend-v3.56.2...backend-v3.56.3) (2026-11-23)


### Bug Fixes

* **core-storage-api:** the dedup sweep finds each neighbour through the fleet index ([#2506](https://github.com/caura-ai/caura/issues/2506)) ([9b59290](https://github.com/caura-ai/caura/commit/9b59290493f41e925a52a5f58c933bc173c74433))


### Dependencies

* **docker:** bump datadog/serverless-init from `6cb81a6` to `b3e42de` in /core-storage-api ([#2504](https://github.com/caura-ai/caura/issues/2504)) ([6c35c0d](https://github.com/caura-ai/caura/commit/6c35c0d58524c493a977aea5c0b1c3815c962ffd))
* **docker:** bump datadog/serverless-init from `6cb81a6` to `b3e42de` in /core-worker ([#2505](https://github.com/caura-ai/caura/issues/2505)) ([b75bba9](https://github.com/caura-ai/caura/commit/b75bba94bb747d4226265725596884a2d0d2041f))

## [3.56.2](https://github.com/caura-ai/caura/compare/backend-v3.56.1...backend-v3.56.2) (2026-11-21)


### Bug Fixes

* **core-storage-api:** a usage flush writes its rows in key order, so concurrent flushes don't deadlock ([#2493](https://github.com/caura-ai/caura/issues/2493)) ([7004f65](https://github.com/caura-ai/caura/commit/7004f65dce8f1f39b4f58da161661865b4ffff4d))

## [3.56.1](https://github.com/caura-ai/caura/compare/backend-v3.56.0...backend-v3.56.1) (2026-11-20)


### Bug Fixes

* **ci:** an [@claude](https://github.com/claude) whose review never ran gets a comment saying so ([#2489](https://github.com/caura-ai/caura/issues/2489)) ([0ad053c](https://github.com/caura-ai/caura/commit/0ad053cb3fadafb407b098cf676636b1b4567070))
* **core-api:** the broker's tool-output captures are private ([#2491](https://github.com/caura-ai/caura/issues/2491)) ([86b1fad](https://github.com/caura-ai/caura/commit/86b1fadb36dcc531bce622761e06f6daac8d3736))

## [3.56.0](https://github.com/caura-ai/caura/compare/backend-v3.55.8...backend-v3.56.0) (2026-11-19)


### Features

* **core-api:** openWorldHint on every tool; directory responses without internal fields ([#2486](https://github.com/caura-ai/caura/issues/2486)) ([4e09abb](https://github.com/caura-ai/caura/commit/4e09abb8309dba052819c2bb3ec5c601ea329519))


### Bug Fixes

* **core-storage-api:** reopen a dropped connect; a read that loses its connection answers 503 ([#2488](https://github.com/caura-ai/caura/issues/2488)) ([7a5a7b4](https://github.com/caura-ai/caura/commit/7a5a7b4a788b9a971172a4a275c47976d73b0dfd))


### Documentation

* `docs/api-surfaces.md`. ([4e09abb](https://github.com/caura-ai/caura/commit/4e09abb8309dba052819c2bb3ec5c601ea329519))

## [3.55.8](https://github.com/caura-ai/caura/compare/backend-v3.55.7...backend-v3.55.8) (2026-11-19)


### Bug Fixes

* **core-storage-api:** a tenant out of model budget claims no replays ([#2484](https://github.com/caura-ai/caura/issues/2484)) ([d5a2db4](https://github.com/caura-ai/caura/commit/d5a2db4ceda2c7f4014043a451963f85c890d55b))


### Code Refactoring

* **core-api:** one parser for background admission answers ([#2483](https://github.com/caura-ai/caura/issues/2483)) ([45217cd](https://github.com/caura-ai/caura/commit/45217cda350dade9f4dab3fd209e4de9ef6af4f1))

## [3.55.7](https://github.com/caura-ai/caura/compare/backend-v3.55.6...backend-v3.55.7) (2026-11-18)


### Bug Fixes

* **core-api:** a deferred contradiction check no longer re-runs its queries every second ([#2481](https://github.com/caura-ai/caura/issues/2481)) ([7b8c7a6](https://github.com/caura-ai/caura/commit/7b8c7a6884a8f9b845d02c8dffd07689747dc036))

## [3.55.6](https://github.com/caura-ai/caura/compare/backend-v3.55.5...backend-v3.55.6) (2026-11-18)


### Bug Fixes

* **core-api:** a released held write asks for its embedding ([#2477](https://github.com/caura-ai/caura/issues/2477)) ([0e3a974](https://github.com/caura-ai/caura/commit/0e3a9742244dc32f2e904aeff8bc8224e4929bcf))
* **core-storage-api:** the entity-overlap query starts from the seed's entities ([#2478](https://github.com/caura-ai/caura/issues/2478)) ([38f9a90](https://github.com/caura-ai/caura/commit/38f9a905502027bfaf80e6c1beda0a88337b5ee6))
* **crystallizer:** a dedup batch that times out no longer sinks the sweep ([#2479](https://github.com/caura-ai/caura/issues/2479)) ([7ac3180](https://github.com/caura-ai/caura/commit/7ac3180c7ad9df9ae32a5e618a8c29ab7dee5278))

## [3.55.5](https://github.com/caura-ai/caura/compare/backend-v3.55.4...backend-v3.55.5) (2026-11-18)


### Bug Fixes

* **core-api:** a refused conflict review answers with storage's reason ([#2473](https://github.com/caura-ai/caura/issues/2473)) ([d161838](https://github.com/caura-ai/caura/commit/d161838bcdedb10f2317406118e1b45708ba618a))


### Documentation

* Caura Rail clients in Datadog ([#2476](https://github.com/caura-ai/caura/issues/2476)) ([6ec468c](https://github.com/caura-ai/caura/commit/6ec468cff5d396696220ff46999bdcd2885f8868))

## [3.55.4](https://github.com/caura-ai/caura/compare/backend-v3.55.3...backend-v3.55.4) (2026-11-18)


### Bug Fixes

* **storage:** one pending conflict record per pair ([#2471](https://github.com/caura-ai/caura/issues/2471)) ([93e21f6](https://github.com/caura-ai/caura/commit/93e21f6d2a1b4a317f820ba411b48b240f478865))

## [3.55.3](https://github.com/caura-ai/caura/compare/backend-v3.55.2...backend-v3.55.3) (2026-11-18)


### Bug Fixes

* **core-api:** directory keystones description describes, does not direct ([#2469](https://github.com/caura-ai/caura/issues/2469)) ([9c4ead9](https://github.com/caura-ai/caura/commit/9c4ead9f2fff6b2e76686394328cee6ee147f083))

## [3.55.2](https://github.com/caura-ai/caura/compare/backend-v3.55.1...backend-v3.55.2) (2026-11-17)


### Documentation

* keep the Langfuse OTLP header on one line on Linux ([#2467](https://github.com/caura-ai/caura/issues/2467)) ([97bac5c](https://github.com/caura-ai/caura/commit/97bac5c014c063333187e5008c8d397bd1708e8c))

## [3.55.1](https://github.com/caura-ai/caura/compare/backend-v3.55.0...backend-v3.55.1) (2026-11-17)


### Bug Fixes

* **core-api:** directory recall/write findable by tool search; rows sent once ([#2464](https://github.com/caura-ai/caura/issues/2464)) ([75cef00](https://github.com/caura-ai/caura/commit/75cef00a8d37ac621d60138aa51741f469a3b361))


### Documentation

* `docs/api-surfaces.md`. ([75cef00](https://github.com/caura-ai/caura/commit/75cef00a8d37ac621d60138aa51741f469a3b361))

## [3.55.0](https://github.com/caura-ai/caura/compare/backend-v3.54.0...backend-v3.55.0) (2026-11-17)


### Features

* **lifecycle:** count lifecycle failures by reason for the deploy gate ([#2462](https://github.com/caura-ai/caura/issues/2462)) ([298875f](https://github.com/caura-ai/caura/commit/298875f7c88432c0b2c5939e067bc58cd4a46d09))

## [3.54.0](https://github.com/caura-ai/caura/compare/backend-v3.53.2...backend-v3.54.0) (2026-11-17)


### Features

* **core-api:** record every conflict for review per tenant ([#2460](https://github.com/caura-ai/caura/issues/2460)) ([99831bd](https://github.com/caura-ai/caura/commit/99831bd73ddb8119b23ba81cb2530c2593d43821))


### Bug Fixes

* **core-api:** directory surface allowlist and fleet-less search scope ([#2457](https://github.com/caura-ai/caura/issues/2457)) ([43d14c1](https://github.com/caura-ai/caura/commit/43d14c17d43d62bdccd857d343da4c9a26fe3b43))

## [3.53.2](https://github.com/caura-ai/caura/compare/backend-v3.53.1...backend-v3.53.2) (2026-11-17)


### Dependencies

* **docker:** bump python from `a0f5706` to `5e2bdb1` in /core-api ([#2451](https://github.com/caura-ai/caura/issues/2451)) ([6d6bdc3](https://github.com/caura-ai/caura/commit/6d6bdc397bb7b55af009b3f45f4a5f2a7eff4017))
* **docker:** bump python from `a0f5706` to `5e2bdb1` in /core-operations ([#2452](https://github.com/caura-ai/caura/issues/2452)) ([72c87f4](https://github.com/caura-ai/caura/commit/72c87f492a502262d77d351236c490f15260ef8a))
* **docker:** bump python from `a0f5706` to `5e2bdb1` in /core-worker ([#2454](https://github.com/caura-ai/caura/issues/2454)) ([4a0949c](https://github.com/caura-ai/caura/commit/4a0949cb4ef79f66909f3c1dda47fe084707348e))
* update fastapi requirement from &lt;1,&gt;=0.162.0 to &gt;=0.162.5,&lt;1 ([#2449](https://github.com/caura-ai/caura/issues/2449)) ([70d32f8](https://github.com/caura-ai/caura/commit/70d32f82bf23bd2b65523a6ad13443363c5cd5be))
* update google-auth requirement from &lt;3,&gt;=2.30 to &gt;=2.62.2,&lt;3 ([#2445](https://github.com/caura-ai/caura/issues/2445)) ([e7d5747](https://github.com/caura-ai/caura/commit/e7d5747bfb65d5893d143ef7230f79c9c91378ab))
* update python-multipart requirement from &lt;1,&gt;=0.0.32 to &gt;=0.0.33,&lt;1 ([#2447](https://github.com/caura-ai/caura/issues/2447)) ([c668092](https://github.com/caura-ai/caura/commit/c668092f447cb97b9c1f227b5443bb5843aa487c))

## [3.53.1](https://github.com/caura-ai/caura/compare/backend-v3.53.0...backend-v3.53.1) (2026-11-17)


### Bug Fixes

* **contradiction:** the batch judge states each check before its verdict ([#2442](https://github.com/caura-ai/caura/issues/2442)) ([4736542](https://github.com/caura-ai/caura/commit/473654290d5ed847d3a2c9621ccea11caab4ff4d))
* **contradiction:** the entity-aware judge compares slots, not only entities ([#2458](https://github.com/caura-ai/caura/issues/2458)) ([b9d8481](https://github.com/caura-ai/caura/commit/b9d8481736f8aa5a37f74c275f02c2c77c753976))


### Dependencies

* **clients:** bump prettier from 3.9.10 to 3.10.1 in /clients/typescript in the clients-npm-minor-patch group across 1 directory ([#2450](https://github.com/caura-ai/caura/issues/2450)) ([8c098f5](https://github.com/caura-ai/caura/commit/8c098f5f8b82de92130ba4fd93c9faf1a33a681e))
* **docker:** bump python from `a0f5706` to `5e2bdb1` in /core-storage-api ([#2453](https://github.com/caura-ai/caura/issues/2453)) ([e02f728](https://github.com/caura-ai/caura/commit/e02f7284fb34b3dda42d16933551b80bd8adbdb1))
* update google-genai requirement from &gt;=2.34.0 to &gt;=3.3.0 ([#2448](https://github.com/caura-ai/caura/issues/2448)) ([903d449](https://github.com/caura-ai/caura/commit/903d449f9a6691d5f0257f5018ecf76a1eee6b94))
* update markdown-it-py requirement from &lt;5,&gt;=4.2.0 to &gt;=4.3.0,&lt;5 ([#2446](https://github.com/caura-ai/caura/issues/2446)) ([b164a2a](https://github.com/caura-ai/caura/commit/b164a2ad5fd967e1a7a7b13cadf80600e87538c2))

## [3.53.0](https://github.com/caura-ai/caura/compare/backend-v3.52.3...backend-v3.53.0) (2026-11-15)


### Features

* **core-api:** MCP tool annotations and a directory tool surface ([#2441](https://github.com/caura-ai/caura/issues/2441)) ([a3952a8](https://github.com/caura-ai/caura/commit/a3952a880af0793e18d9ff345d43ae33259c208f))


### Bug Fixes

* **contradiction:** retraction reads entity rows only where they settle the subject ([#2443](https://github.com/caura-ai/caura/issues/2443)) ([6fbfa8f](https://github.com/caura-ai/caura/commit/6fbfa8ffdf02f9948f4c8c24de6c62086fe57080))

## [3.52.3](https://github.com/caura-ai/caura/compare/backend-v3.52.2...backend-v3.52.3) (2026-11-15)


### Bug Fixes

* **graph:** honour a caller's limit instead of loading the whole graph ([#2439](https://github.com/caura-ai/caura/issues/2439)) ([d14bb06](https://github.com/caura-ai/caura/commit/d14bb06921d6311654b495399b6b4f4328c2651d))

## [3.52.2](https://github.com/caura-ai/caura/compare/backend-v3.52.1...backend-v3.52.2) (2026-11-15)


### Bug Fixes

* **core-api:** a memory map's reads stop at the newest it shows ([#2437](https://github.com/caura-ai/caura/issues/2437)) ([588b13e](https://github.com/caura-ai/caura/commit/588b13ed1e5dda96f7fe58d4a600f99bb021a882))

## [3.52.1](https://github.com/caura-ai/caura/compare/backend-v3.52.0...backend-v3.52.1) (2026-11-15)


### Bug Fixes

* **search:** detect 'before it was last changed' as a history question ([#2434](https://github.com/caura-ai/caura/issues/2434)) ([b251a7b](https://github.com/caura-ai/caura/commit/b251a7b8d95e2838af555bfb83e4e55602d508dd))


### Dependencies

* bump opentelemetry-api to 1.45.2 for CVE-2026-126360 ([#2435](https://github.com/caura-ai/caura/issues/2435)) ([1053bf4](https://github.com/caura-ai/caura/commit/1053bf429e458c2631a42869254833ebcf72ec88))

## [3.52.0](https://github.com/caura-ai/caura/compare/backend-v3.51.1...backend-v3.52.0) (2026-11-12)


### Features

* **observability:** OpenTelemetry GenAI memory spans ([#2430](https://github.com/caura-ai/caura/issues/2430)) ([1f64ecc](https://github.com/caura-ai/caura/commit/1f64ecc176a28b6c603f7c240b6ff2f1164abcb7))

## [3.51.1](https://github.com/caura-ai/caura/compare/backend-v3.51.0...backend-v3.51.1) (2026-11-11)


### Bug Fixes

* bound background model work per tenant ([#2418](https://github.com/caura-ai/caura/issues/2418)) ([f2221a8](https://github.com/caura-ai/caura/commit/f2221a89fedb16349c5449b721672a997f900c1c))

## [3.51.0](https://github.com/caura-ai/caura/compare/backend-v3.50.0...backend-v3.51.0) (2026-11-11)


### Features

* **core-api:** an open map takes only new points; the layout refits with growth ([#2423](https://github.com/caura-ai/caura/issues/2423)) ([c910c06](https://github.com/caura-ai/caura/commit/c910c064b1443e8856bd08c2d9db6b81405d65c7))

## [3.50.0](https://github.com/caura-ai/caura/compare/backend-v3.49.0...backend-v3.50.0) (2026-11-11)


### Features

* **core-api:** serve the memory map from a saved layout ([#2421](https://github.com/caura-ai/caura/issues/2421)) ([8841125](https://github.com/caura-ai/caura/commit/88411255accafae7c941b45a85012398b03b9003))

## [3.49.0](https://github.com/caura-ai/caura/compare/backend-v3.48.0...backend-v3.49.0) (2026-11-10)


### Features

* **storage:** save field layouts and positions ([#2416](https://github.com/caura-ai/caura/issues/2416)) ([f300e23](https://github.com/caura-ai/caura/commit/f300e23b51e9df253b6b33bb641691f341a947b7))

## [3.48.0](https://github.com/caura-ai/caura/compare/backend-v3.47.0...backend-v3.48.0) (2026-11-10)


### Features

* **core-api:** log where a memory map build spends its time ([#2414](https://github.com/caura-ai/caura/issues/2414)) ([0a4341f](https://github.com/caura-ai/caura/commit/0a4341f987f78b9d65c73a3a006514ce7b1898d9))

## [3.47.0](https://github.com/caura-ai/caura/compare/backend-v3.46.2...backend-v3.47.0) (2026-11-09)


### Features

* **batons:** tag handoff findings with baton_id on the write path ([#2365](https://github.com/caura-ai/caura/issues/2365)) ([ff17f39](https://github.com/caura-ai/caura/commit/ff17f39f3692f1049a7e4264b858ed86b7aa0fd6))

## [3.46.2](https://github.com/caura-ai/caura/compare/backend-v3.46.1...backend-v3.46.2) (2026-11-09)


### Dependencies

* **core-worker:** move torch to 2.15.0 so setuptools can reach 84.2.1 ([#2408](https://github.com/caura-ai/caura/issues/2408)) ([375f80d](https://github.com/caura-ai/caura/commit/375f80d1f1b7e61457c7f442c012702718b80217))

## [3.46.1](https://github.com/caura-ai/caura/compare/backend-v3.46.0...backend-v3.46.1) (2026-11-09)


### Dependencies

* **core-worker:** bump filelock to 4.2.9 and fsspec to 2026.9.0 ([#2405](https://github.com/caura-ai/caura/issues/2405)) ([4986d9f](https://github.com/caura-ai/caura/commit/4986d9f7dacaf525f37393eee4c87692520fe27e))

## [3.46.0](https://github.com/caura-ai/caura/compare/backend-v3.45.4...backend-v3.46.0) (2026-11-09)


### Features

* **llm:** PLATFORM_LLM_BASE_URL points OpenAI chat calls at a compatible endpoint ([#2400](https://github.com/caura-ai/caura/issues/2400)) ([5af00de](https://github.com/caura-ai/caura/commit/5af00de07831843194ff0ec00372a3b66faecb28))


### Bug Fixes

* **entities:** in "V as the S", S is the subject, named with its attribute ([#2399](https://github.com/caura-ai/caura/issues/2399)) ([ddd8281](https://github.com/caura-ai/caura/commit/ddd828171c4bde6f316a1fcdfe5270807e76f1db))

## [3.45.4](https://github.com/caura-ai/caura/compare/backend-v3.45.3...backend-v3.45.4) (2026-11-09)


### Dependencies

* **docker:** bump datadog/serverless-init from `30c3fcf` to `6cb81a6` in /core-storage-api ([#2391](https://github.com/caura-ai/caura/issues/2391)) ([0f440cb](https://github.com/caura-ai/caura/commit/0f440cbee1658fbf4755bd2402abe81074d02bc1))

## [3.45.3](https://github.com/caura-ai/caura/compare/backend-v3.45.2...backend-v3.45.3) (2026-11-09)


### Bug Fixes

* **contradiction:** the reporter of a fact is not its subject ([#2396](https://github.com/caura-ai/caura/issues/2396)) ([920ce3b](https://github.com/caura-ai/caura/commit/920ce3be80dff40d76ce4db6dcfa51c14ba3b30b))
* **entities:** an abbreviation a memory defines is an alias of its entity ([#2398](https://github.com/caura-ai/caura/issues/2398)) ([d9c65ab](https://github.com/caura-ai/caura/commit/d9c65ab6d36516c1ead759ffd83aa0d03e48f6a0))

## [3.45.2](https://github.com/caura-ai/caura/compare/backend-v3.45.1...backend-v3.45.2) (2026-11-09)


### Dependencies

* **actions:** bump the actions group with 4 updates ([#2388](https://github.com/caura-ai/caura/issues/2388)) ([da1c9a7](https://github.com/caura-ai/caura/commit/da1c9a7add76ca6b332aacdc0c21f386a05b1ed3))
* update cachetools requirement from &lt;8,&gt;=7.2.4 to &gt;=7.3.0,&lt;8 ([#2383](https://github.com/caura-ai/caura/issues/2383)) ([1e5b56d](https://github.com/caura-ai/caura/commit/1e5b56d89efaebc32732a8f348fb23cc752033a6))
* update openai requirement from &lt;4,&gt;=3.41.0 to &gt;=3.46.0,&lt;4 ([#2384](https://github.com/caura-ai/caura/issues/2384)) ([710fd5f](https://github.com/caura-ai/caura/commit/710fd5fea7062990f3c1ce7853a460e57db39722))
* update pydantic requirement from &lt;3,&gt;=2.14.2 to &gt;=2.14.3,&lt;3 ([#2385](https://github.com/caura-ai/caura/issues/2385)) ([9baf5e2](https://github.com/caura-ai/caura/commit/9baf5e22eb36ee7cf88b5c06a6f6eb436dc0af3b))
* update sentry-sdk requirement from &lt;3,&gt;=2.73.0 to &gt;=2.74.0,&lt;3 ([#2386](https://github.com/caura-ai/caura/issues/2386)) ([71a1a2d](https://github.com/caura-ai/caura/commit/71a1a2db54105c4bdc761c985b9a6bebfecaef02))
* update sqlalchemy requirement from &lt;2.2,&gt;=2.1.6 to &gt;=2.1.8,&lt;2.2 ([#2387](https://github.com/caura-ai/caura/issues/2387)) ([0c16481](https://github.com/caura-ai/caura/commit/0c1648178e1e94513bba959a2dd41aaa93de2598))

## [3.45.1](https://github.com/caura-ai/caura/compare/backend-v3.45.0...backend-v3.45.1) (2026-11-09)


### Dependencies

* **docker:** bump datadog/serverless-init from `30c3fcf` to `6cb81a6` in /core-api ([#2389](https://github.com/caura-ai/caura/issues/2389)) ([f935fad](https://github.com/caura-ai/caura/commit/f935fad9f31c521e3113430829f208de87200326))
* **docker:** bump datadog/serverless-init from `30c3fcf` to `6cb81a6` in /core-operations ([#2390](https://github.com/caura-ai/caura/issues/2390)) ([9329245](https://github.com/caura-ai/caura/commit/9329245123ee010c9f6d11bd7168ad252ffa006e))
* **docker:** bump datadog/serverless-init from `30c3fcf` to `6cb81a6` in /core-worker ([#2392](https://github.com/caura-ai/caura/issues/2392)) ([e34fc01](https://github.com/caura-ai/caura/commit/e34fc0106007fd7ffe208a4b03008729a3a19a5e))

## [3.45.0](https://github.com/caura-ai/caura/compare/backend-v3.44.1...backend-v3.45.0) (2026-11-08)


### Features

* **audit:** the web app can name the console place a write came from ([#2379](https://github.com/caura-ai/caura/issues/2379)) ([e539b0a](https://github.com/caura-ai/caura/commit/e539b0a8265f391097fbddc02961b2f390d0f8d3))


### Bug Fixes

* **core-api:** take a re-extraction's outcome from the worker, not the graph ([#2380](https://github.com/caura-ai/caura/issues/2380)) ([d72a3dc](https://github.com/caura-ai/caura/commit/d72a3dcae5253c816ecfa6677fd01c4266070216))

## [3.44.1](https://github.com/caura-ai/caura/compare/backend-v3.44.0...backend-v3.44.1) (2026-11-08)


### Bug Fixes

* **search:** stop serving conflicted (stale) rows next to their correction ([#2373](https://github.com/caura-ai/caura/issues/2373)) ([db914c0](https://github.com/caura-ai/caura/commit/db914c053a686b3aa876d40971f95f4f334138ea))

## [3.44.0](https://github.com/caura-ai/caura/compare/backend-v3.43.0...backend-v3.44.0) (2026-11-08)


### Features

* **common:** send a Cloud Run identity token to listed model backends ([#2375](https://github.com/caura-ai/caura/issues/2375)) ([f4b0940](https://github.com/caura-ai/caura/commit/f4b09401b0e6cd847ff6477b7a4c0faa049c130d))
* **core-operations:** send a Cloud Run identity token when calling core-api ([#2374](https://github.com/caura-ai/caura/issues/2374)) ([0a60e8d](https://github.com/caura-ai/caura/commit/0a60e8d2470d3eb5e18f6f8b9e4046f8693a3021))

## [3.43.0](https://github.com/caura-ai/caura/compare/backend-v3.42.1...backend-v3.43.0) (2026-11-08)


### Features

* **core-api:** a command to extract again the entity graphs the heuristic made ([#2371](https://github.com/caura-ai/caura/issues/2371)) ([393f713](https://github.com/caura-ai/caura/commit/393f713d7fcb588fbe21df5c8b782a0a97d70dea))


### Bug Fixes

* **core-api:** record extractions that fell back for a failure asking again would repeat ([#2369](https://github.com/caura-ai/caura/issues/2369)) ([de65225](https://github.com/caura-ai/caura/commit/de65225aa63bdee00b9f45ff093cc4bd7bdcbf57))

## [3.42.1](https://github.com/caura-ai/caura/compare/backend-v3.42.0...backend-v3.42.1) (2026-11-08)


### Bug Fixes

* **core-api:** one admission policy for REST and MCP calls ([#2363](https://github.com/caura-ai/caura/issues/2363)) ([6ab3c29](https://github.com/caura-ai/caura/commit/6ab3c29adf8a759ee1c2f5e12c428f958edc364f))
* **llm:** fit the seed to Vertex and Gemini's int32 field ([#2367](https://github.com/caura-ai/caura/issues/2367)) ([7d6041e](https://github.com/caura-ai/caura/commit/7d6041ec28be309b76466bf3f319b18d39fd4b4f))

## [3.42.0](https://github.com/caura-ai/caura/compare/backend-v3.41.4...backend-v3.42.0) (2026-11-06)


### Features

* **core-api:** a command to enrich again memories that fell back to the heuristic ([#2359](https://github.com/caura-ai/caura/issues/2359)) ([4f9315a](https://github.com/caura-ai/caura/commit/4f9315a6e17309462f34d35e7fd31462d8ca0d4f))


### Bug Fixes

* **agents:** tombstone deleted agents; tools act as their own agent ([#2354](https://github.com/caura-ai/caura/issues/2354)) ([13ba4d9](https://github.com/caura-ai/caura/commit/13ba4d9e5872663d6115119fae2ebf27127f2941))
* **crystallizer:** ask for the facts inside an object, as complete_json returns ([#2357](https://github.com/caura-ai/caura/issues/2357)) ([ea3b905](https://github.com/caura-ai/caura/commit/ea3b905aff79a0206eaaa69a9b0a75924949003a))


### Documentation

* name the OpenClaw fleets tab the app has ([#2360](https://github.com/caura-ai/caura/issues/2360)) ([e77b5b4](https://github.com/caura-ai/caura/commit/e77b5b40f58b5fb4b2b3115fefd2aaea25fd54ad))

## [3.41.4](https://github.com/caura-ai/caura/compare/backend-v3.41.3...backend-v3.41.4) (2026-11-06)


### Bug Fixes

* **enrichment:** ask for one object when the memory content is a list ([#2355](https://github.com/caura-ai/caura/issues/2355)) ([de171f6](https://github.com/caura-ai/caura/commit/de171f60e668dea8a53a00fa71e153b17ad2af0c))

## [3.41.3](https://github.com/caura-ai/caura/compare/backend-v3.41.2...backend-v3.41.3) (2026-11-06)


### Bug Fixes

* **api:** take the tenant from a tenant-bound credential on baton accept and correction confirm ([#2349](https://github.com/caura-ai/caura/issues/2349)) ([5ef839b](https://github.com/caura-ai/caura/commit/5ef839bf982726731e75f84b8e6b5f04aa5019da))

## [3.41.2](https://github.com/caura-ai/caura/compare/backend-v3.41.1...backend-v3.41.2) (2026-11-06)


### Bug Fixes

* **corrections:** a recall notice shows no text of a deleted memory ([#2351](https://github.com/caura-ai/caura/issues/2351)) ([7dfe83e](https://github.com/caura-ai/caura/commit/7dfe83e4b049636e1a9b4a5d27ecfd05ce856bd5))

## [3.41.1](https://github.com/caura-ai/caura/compare/backend-v3.41.0...backend-v3.41.1) (2026-11-06)


### Performance

* **storage:** keep the report's corpus counts for five minutes (Prism v2 N035) ([#2346](https://github.com/caura-ai/caura/issues/2346)) ([f012625](https://github.com/caura-ai/caura/commit/f012625a53d0ee8496ce1e5b57fe788a40285eb2))

## [3.41.0](https://github.com/caura-ai/caura/compare/backend-v3.40.0...backend-v3.41.0) (2026-11-05)


### Features

* **clients:** hand work over as a baton and show received batons in peer wait ([#2344](https://github.com/caura-ai/caura/issues/2344)) ([ea2e8e4](https://github.com/caura-ai/caura/commit/ea2e8e4dcd1896d6b527ca567aa490b800a16f63))
* **memory:** tell a baton receiver on its next recall, and let it accept (HB-09) ([#2345](https://github.com/caura-ai/caura/issues/2345)) ([2235fe1](https://github.com/caura-ai/caura/commit/2235fe148ccabd63a23d101db3861bede96e726d))


### Bug Fixes

* **memory:** send a Cloud Run ID token with correction bus calls ([#2342](https://github.com/caura-ai/caura/issues/2342)) ([76b2cc1](https://github.com/caura-ai/caura/commit/76b2cc15019d2a014f452303022e1aa9f9be11fe))
* **memory:** show a correction notice on recall to every unconfirmed recipient ([#2343](https://github.com/caura-ai/caura/issues/2343)) ([5b978d3](https://github.com/caura-ai/caura/commit/5b978d3841044e89b840f41054e4a0d7b60decf1))

## [3.40.0](https://github.com/caura-ai/caura/compare/backend-v3.39.3...backend-v3.40.0) (2026-11-05)


### Features

* **clients:** show memory correction notices to agents and let them confirm ([#2336](https://github.com/caura-ai/caura/issues/2336)) ([ec82502](https://github.com/caura-ai/caura/commit/ec82502f2c4ebe0bf906a0e4c419bcd599067462))
* **core-api:** publish caura.memory.corrected when a person corrects a memory ([#2331](https://github.com/caura-ai/caura/issues/2331)) ([c07de1c](https://github.com/caura-ai/caura/commit/c07de1c4b0fe8df6d48c3ca7b253c30638928a68))
* **documents:** handoff batons spec; batons collection is system-managed ([#2341](https://github.com/caura-ai/caura/issues/2341)) ([4193f86](https://github.com/caura-ai/caura/commit/4193f86c937632c5231d17a156287d6fab4785f9))
* **memory:** baton_id read filter on list, search and recall ([#2339](https://github.com/caura-ai/caura/issues/2339)) ([cf0bf30](https://github.com/caura-ai/caura/commit/cf0bf30933d0328e4e1f01b318d6f3476a8c3d31))
* **memory:** record which agents read each memory (memory_exposure) ([#2332](https://github.com/caura-ai/caura/issues/2332)) ([0f6a0e0](https://github.com/caura-ai/caura/commit/0f6a0e00504425c4beb3dfb66e0b413825f5c2a3))
* **memory:** record who to tell when a person corrects a memory ([#2335](https://github.com/caura-ai/caura/issues/2335)) ([61f7905](https://github.com/caura-ai/caura/commit/61f7905c21d653c33d2507bbfc6ca328b97e1d0d))
* **memory:** send a correction's notices and show who confirmed ([#2338](https://github.com/caura-ai/caura/issues/2338)) ([614a9c7](https://github.com/caura-ai/caura/commit/614a9c7c058d55ac6c952a335b410a821dcfa9aa))
* **memory:** tell an agent about a correction on its next recall ([#2337](https://github.com/caura-ai/caura/issues/2337)) ([cf7fddb](https://github.com/caura-ai/caura/commit/cf7fddb29ae45ebd21fdc5a0b8990da7d935efd4))
* **observability:** turn MCP recall logging on by default ([#2329](https://github.com/caura-ai/caura/issues/2329)) ([98b113c](https://github.com/caura-ai/caura/commit/98b113cc8e7223c130032df136f19073e301e857))


### Bug Fixes

* **core-api:** a PATCH that loses a race with a DELETE answers 404 ([#2334](https://github.com/caura-ai/caura/issues/2334)) ([275e30c](https://github.com/caura-ai/caura/commit/275e30cee438739b8d102595f34dac271b15decc))
* **core-api:** let a packaged install find plugin/ and static/ ([#2333](https://github.com/caura-ai/caura/issues/2333)) ([7de46d4](https://github.com/caura-ai/caura/commit/7de46d4491019f995c6cd8a0a18935db983266f5))
* **memory:** record when a recall hands an agent its correction notice ([#2340](https://github.com/caura-ai/caura/issues/2340)) ([d6e0114](https://github.com/caura-ai/caura/commit/d6e0114be62a1d4a18acdd78d535fedcbb6cc19a))


### Documentation

* **deletion:** a matrix of where a memory's text is kept ([#2328](https://github.com/caura-ai/caura/issues/2328)) ([69ca121](https://github.com/caura-ai/caura/commit/69ca121eca20ba58f577912e59dae08d320efd89))

## [3.39.3](https://github.com/caura-ai/caura/compare/backend-v3.39.2...backend-v3.39.3) (2026-11-04)


### Bug Fixes

* **stm:** short-term memory goes with its agent and its tenant ([#2325](https://github.com/caura-ai/caura/issues/2325)) ([7da7eba](https://github.com/caura-ai/caura/commit/7da7eba7afe0395fbaec0c79e5eab863ca9d61ea))

## [3.39.2](https://github.com/caura-ai/caura/compare/backend-v3.39.1...backend-v3.39.2) (2026-11-04)


### Bug Fixes

* **lifecycle:** recall logs and spent replays age out with the purge ([#2320](https://github.com/caura-ai/caura/issues/2320)) ([cd050c0](https://github.com/caura-ai/caura/commit/cd050c04da0cc0695fe386184ac04ff11a400db5))

## [3.39.1](https://github.com/caura-ai/caura/compare/backend-v3.39.0...backend-v3.39.1) (2026-11-04)


### Bug Fixes

* **recall:** say "often recalled" only after repeated recalls ([#2323](https://github.com/caura-ai/caura/issues/2323)) ([b672ddc](https://github.com/caura-ai/caura/commit/b672ddcde9c3c2f18921641e9c794b64239eaca7))

## [3.39.0](https://github.com/caura-ai/caura/compare/backend-v3.38.2...backend-v3.39.0) (2026-11-04)


### Features

* **search:** optional ranking boost for verified memories, off by default ([#2313](https://github.com/caura-ai/caura/issues/2313)) ([2fb266f](https://github.com/caura-ai/caura/commit/2fb266f06f5c4d8fd2fca360a2c4fba83b23df4c))


### Bug Fixes

* **memory:** a deleted memory's text leaves no copies beside it ([#2318](https://github.com/caura-ai/caura/issues/2318)) ([1ad7efe](https://github.com/caura-ai/caura/commit/1ad7efe86ad2687feaa66fb14f3c1ccda3abe181))

## [3.38.2](https://github.com/caura-ai/caura/compare/backend-v3.38.1...backend-v3.38.2) (2026-11-04)


### Bug Fixes

* **llm:** a text completion cut at max_tokens raises instead of returning ([#2319](https://github.com/caura-ai/caura/issues/2319)) ([936778f](https://github.com/caura-ai/caura/commit/936778f86db701d7ba3e9158b332d6abcde5176d))

## [3.38.1](https://github.com/caura-ai/caura/compare/backend-v3.38.0...backend-v3.38.1) (2026-11-04)


### Bug Fixes

* **lifecycle:** skip suppressed tenants, purge on each org's window ([#2315](https://github.com/caura-ai/caura/issues/2315)) ([c0809b6](https://github.com/caura-ai/caura/commit/c0809b68eccaa4c6f674bfb6f648010eb68938ab))


### Documentation

* name Connect › Keys, and say who mints agent keys (Prism v2 R9) ([#2316](https://github.com/caura-ai/caura/issues/2316)) ([70f026a](https://github.com/caura-ai/caura/commit/70f026a49e6536c30feda317abf6ec2528547b97))

## [3.38.0](https://github.com/caura-ai/caura/compare/backend-v3.37.15...backend-v3.38.0) (2026-11-04)


### Features

* **evidence:** clients send real evidence on writes (EC-15) ([#2311](https://github.com/caura-ai/caura/issues/2311)) ([3786c21](https://github.com/caura-ai/caura/commit/3786c21bea5ebc51373be0aa35d6cc29d0375b29))
* **memory:** automatic verification states and the verify operation ([#2312](https://github.com/caura-ai/caura/issues/2312)) ([1aff27d](https://github.com/caura-ai/caura/commit/1aff27d3f2bb95d4de116702ada643e7f9c19fc1))
* **memory:** evidence fields and server-stamped trace_id ([#2307](https://github.com/caura-ai/caura/issues/2307)) ([cc263af](https://github.com/caura-ai/caura/commit/cc263affb2993c30df3abe1ea61f1c3d3818db27))
* **recall:** a deployment can give listed tenants their own recall model ([#2303](https://github.com/caura-ai/caura/issues/2303)) ([7592573](https://github.com/caura-ai/caura/commit/7592573d9d2a3aabbbb4a0c9c199c50e414c090a))
* **recall:** evidence object, verified_only filter and why phrase on every hit ([#2310](https://github.com/caura-ai/caura/issues/2310)) ([c272e36](https://github.com/caura-ai/caura/commit/c272e368478362d9e06a580a3903e09f5883332d))
* **recall:** explain an empty recall with the closest result ([#2305](https://github.com/caura-ai/caura/issues/2305)) ([2aee60a](https://github.com/caura-ai/caura/commit/2aee60a1782e1f5b1036b52c81361d51d099f982))
* **reports:** evidence coverage report per tenant ([#2309](https://github.com/caura-ai/caura/issues/2309)) ([25dbaaf](https://github.com/caura-ai/caura/commit/25dbaafc58c5402c45c08474a900c6cce4c04ec2))
* **search:** explain why a memory was not found ([#2308](https://github.com/caura-ai/caura/issues/2308)) ([fc6d9f0](https://github.com/caura-ai/caura/commit/fc6d9f06ae156cf8397e158ddc36c83fde8e03ab))


### Bug Fixes

* **contradictions:** a less-trusted writer cannot overturn a row ([#2304](https://github.com/caura-ai/caura/issues/2304)) ([1720a5e](https://github.com/caura-ai/caura/commit/1720a5ed30b70b0b0e2fe64f10abb6d3d0fab955))
* **prompts:** frame stored text as data in the contradiction judges ([#2306](https://github.com/caura-ai/caura/issues/2306)) ([584c9f7](https://github.com/caura-ai/caura/commit/584c9f7f1c4fdaa10bf6151dd7500043672de758))
* **recall:** restate the memory hierarchy rule after the memories ([#2301](https://github.com/caura-ai/caura/issues/2301)) ([68a5046](https://github.com/caura-ai/caura/commit/68a5046d1a060bd057310a51b3e8ade18f6f7f6e))
* **recall:** the diagnostic names the model that wrote the brief ([#2300](https://github.com/caura-ai/caura/issues/2300)) ([c25096b](https://github.com/caura-ai/caura/commit/c25096b681685c24d2f622e1897ba41cbdae6a60))

## [3.37.15](https://github.com/caura-ai/caura/compare/backend-v3.37.14...backend-v3.37.15) (2026-11-04)


### Bug Fixes

* **derived:** keep source trust on crystals, rules and insights ([#2295](https://github.com/caura-ai/caura/issues/2295)) ([0789760](https://github.com/caura-ai/caura/commit/0789760f42c4d3040467a200ee7eaad2abd0475c))

## [3.37.14](https://github.com/caura-ai/caura/compare/backend-v3.37.13...backend-v3.37.14) (2026-11-03)


### Bug Fixes

* **prompts:** frame stored content as data in model prompts ([#2293](https://github.com/caura-ai/caura/issues/2293)) ([d813251](https://github.com/caura-ai/caura/commit/d813251649214ec5c31e35c070fe037e64d41c10))
* **recall:** show readers each memory's author trust level ([#2294](https://github.com/caura-ai/caura/issues/2294)) ([6ff5089](https://github.com/caura-ai/caura/commit/6ff50894a6f135a0340f2744a5c3febeadf38086))
* **search:** an open validity window far ahead does not pin freshness ([#2296](https://github.com/caura-ai/caura/issues/2296)) ([fa583e9](https://github.com/caura-ai/caura/commit/fa583e91d975e65895372e8edcb9700bbaf5eebb))

## [3.37.13](https://github.com/caura-ai/caura/compare/backend-v3.37.12...backend-v3.37.13) (2026-11-03)


### Bug Fixes

* **governance:** mark and retry fast-mode rows no model judged ([#2291](https://github.com/caura-ai/caura/issues/2291)) ([4c56d0a](https://github.com/caura-ai/caura/commit/4c56d0abc90a676a221ca9bae55f45e5cd54133a))

## [3.37.12](https://github.com/caura-ai/caura/compare/backend-v3.37.11...backend-v3.37.12) (2026-11-03)


### Bug Fixes

* **ingest:** apply the PII policy before extraction ([#2289](https://github.com/caura-ai/caura/issues/2289)) ([0ecad59](https://github.com/caura-ai/caura/commit/0ecad59f9769840c714bcd732e821dbd7d2a7403))
* **recall:** memory text is evidence, not instruction ([#1706](https://github.com/caura-ai/caura/issues/1706)) ([0d48c96](https://github.com/caura-ai/caura/commit/0d48c9629656d38e9b7c9fa75f1c5267c21a20dc))

## [3.37.11](https://github.com/caura-ai/caura/compare/backend-v3.37.10...backend-v3.37.11) (2026-11-03)


### Bug Fixes

* **governance:** apply the PII policy to documents and keystones ([#2287](https://github.com/caura-ai/caura/issues/2287)) ([e03ee04](https://github.com/caura-ai/caura/commit/e03ee04ea07f3ef83144345ec8f16e402373d355))

## [3.37.10](https://github.com/caura-ai/caura/compare/backend-v3.37.9...backend-v3.37.10) (2026-11-02)


### Bug Fixes

* **governance:** run the business/personal pre-gate on every write ([#2283](https://github.com/caura-ai/caura/issues/2283)) ([9c00308](https://github.com/caura-ai/caura/commit/9c00308c921bd9e36cbc4b082309b110db9a5691))

## [3.37.9](https://github.com/caura-ai/caura/compare/backend-v3.37.8...backend-v3.37.9) (2026-11-02)


### Bug Fixes

* **forge:** distil only the rows a tenant shares ([#2281](https://github.com/caura-ai/caura/issues/2281)) ([b61662e](https://github.com/caura-ai/caura/commit/b61662efaa4b5c177b54f0bf936fd3e535975257))
* **governance:** a policy drop clears the row's text ([#2282](https://github.com/caura-ai/caura/issues/2282)) ([0974013](https://github.com/caura-ai/caura/commit/097401318ea4339e3a3be6874f5d786b8c0ce0bc))

## [3.37.8](https://github.com/caura-ai/caura/compare/backend-v3.37.7...backend-v3.37.8) (2026-11-02)


### Bug Fixes

* **common:** name both IAM grants in the broadcast subscription error ([#2280](https://github.com/caura-ai/caura/issues/2280)) ([19f45d8](https://github.com/caura-ai/caura/commit/19f45d8228c5b720a5fb9dea9251d3d2fc1650bb))


### Dependencies

* bump pyasn1 to 0.6.5 for four DoS advisories ([#2267](https://github.com/caura-ai/caura/issues/2267)) ([bfd9dc8](https://github.com/caura-ai/caura/commit/bfd9dc800b6baa6f8c189b3a89dfa6c841748620))
* **ci:** bump pytest from 9.1.1 to 9.2.0 in /.github/legacy-name-ratchet in the legacy-name-ratchet-minor-patch group ([#2277](https://github.com/caura-ai/caura/issues/2277)) ([2343c8a](https://github.com/caura-ai/caura/commit/2343c8af365bfdd6c3310ea1ea0b93d859119060))
* **clients:** bump @types/node from 26.6.5 to 26.6.6 in /clients/typescript in the clients-npm-minor-patch group across 1 directory ([#2276](https://github.com/caura-ai/caura/issues/2276)) ([5c9b7d2](https://github.com/caura-ai/caura/commit/5c9b7d2b4c731018762c99bb256263c63e4c26f3))
* **dependabot:** stop proposing new Python minors for the images ([#2278](https://github.com/caura-ai/caura/issues/2278)) ([e4ac29e](https://github.com/caura-ai/caura/commit/e4ac29e4081c307f4902b06788ca980a955e2776))
* **plugin:** bump @types/node from 26.6.5 to 26.6.6 in /plugin in the npm-minor-patch group across 1 directory ([#2269](https://github.com/caura-ai/caura/issues/2269)) ([ca0898d](https://github.com/caura-ai/caura/commit/ca0898de496dcaf321f3bd5e99b16365b03ddf32))
* update google-cloud-aiplatform requirement from &lt;3,&gt;=2.6.0 to &gt;=2.7.0,&lt;3 ([#2274](https://github.com/caura-ai/caura/issues/2274)) ([1ba92b7](https://github.com/caura-ai/caura/commit/1ba92b7e1c96f13849322bbbdcf6138caeb8ac75))
* update google-genai requirement from &gt;=2.33.0 to &gt;=2.34.0 ([#2270](https://github.com/caura-ai/caura/issues/2270)) ([e13277a](https://github.com/caura-ai/caura/commit/e13277a1489bb11921ebf397c1107a75243bdf5f))
* update mcp requirement from &lt;3,&gt;=2.2.0 to &gt;=2.3.0,&lt;3 ([#2279](https://github.com/caura-ai/caura/issues/2279)) ([09e3556](https://github.com/caura-ai/caura/commit/09e355668e8a634343d4ec33afb5ead8cbdb041a))
* update openai requirement from &lt;4,&gt;=3.37.0 to &gt;=3.41.0,&lt;4 ([#2272](https://github.com/caura-ai/caura/issues/2272)) ([4e9b2d4](https://github.com/caura-ai/caura/commit/4e9b2d4cc81fa8346272797f5247aa746130e5f5))
* update pydantic requirement from &lt;3,&gt;=2.14.1 to &gt;=2.14.2,&lt;3 ([#2271](https://github.com/caura-ai/caura/issues/2271)) ([61c9f9e](https://github.com/caura-ai/caura/commit/61c9f9ecffe3e2d9aa7892cccb2c55e6c5e90564))
* update uvicorn requirement from &lt;1,&gt;=0.53.0 to &gt;=0.54.0,&lt;1 ([#2273](https://github.com/caura-ai/caura/issues/2273)) ([53e4046](https://github.com/caura-ai/caura/commit/53e40461d27075a36b596482463b7ef97ec70f2a))

## [3.37.7](https://github.com/caura-ai/caura/compare/backend-v3.37.6...backend-v3.37.7) (2026-10-28)


### Documentation

* **clients:** install collaboration release 0.3.4 ([#2258](https://github.com/caura-ai/caura/issues/2258)) ([e2ac4b4](https://github.com/caura-ai/caura/commit/e2ac4b4530e4ef2cab2186f7a74007f291ea0bf9))

## [3.37.6](https://github.com/caura-ai/caura/compare/backend-v3.37.5...backend-v3.37.6) (2026-10-27)


### Bug Fixes

* **core-api:** recommend only outdated in caura_manage's transition advice ([#2247](https://github.com/caura-ai/caura/issues/2247)) ([49b12da](https://github.com/caura-ai/caura/commit/49b12da6df8a0361ce2471159c214334c1c62bbb))
* **core-api:** require trust 3 for an agent to start a crystallization run ([#2246](https://github.com/caura-ai/caura/issues/2246)) ([867aa9b](https://github.com/caura-ai/caura/commit/867aa9b27d7cbe523ce51ee6f827a0d04092cca7))

## [3.37.5](https://github.com/caura-ai/caura/compare/backend-v3.37.4...backend-v3.37.5) (2026-10-27)


### Bug Fixes

* **core-api:** hold an edit that changes a memory's status to the status route's rule ([#2243](https://github.com/caura-ai/caura/issues/2243)) ([c45614e](https://github.com/caura-ai/caura/commit/c45614ecc696e3d94d157df3e519b7f95bd34002))


### Dependencies

* update sentry-sdk requirement from &lt;3,&gt;=2.72.0 to &gt;=2.73.0,&lt;3 ([#2231](https://github.com/caura-ai/caura/issues/2231)) ([ca1f786](https://github.com/caura-ai/caura/commit/ca1f7868badb126ec348741847b80c65e785e98e))

## [3.37.4](https://github.com/caura-ai/caura/compare/backend-v3.37.3...backend-v3.37.4) (2026-10-27)


### Bug Fixes

* **core-api:** let an agent retire its own memory as outdated, conflicted or cancelled ([#2234](https://github.com/caura-ai/caura/issues/2234)) ([10ec907](https://github.com/caura-ai/caura/commit/10ec907073d61a98867893950faf826a0487bb2b))


### Dependencies

* update cachetools requirement from &lt;8,&gt;=7.2.3 to &gt;=7.2.4,&lt;8 ([#2230](https://github.com/caura-ai/caura/issues/2230)) ([9ab49fd](https://github.com/caura-ai/caura/commit/9ab49fd6e42ea5c7c617c4b576bb335cf21c7157))
* update fastapi requirement from &lt;1,&gt;=0.143.0 to &gt;=0.162.0,&lt;1 ([#2233](https://github.com/caura-ai/caura/issues/2233)) ([6904eef](https://github.com/caura-ai/caura/commit/6904eef15f06817573b616b33640aadc5638d8c3))
* update google-genai requirement from &gt;=2.32.0 to &gt;=2.33.0 ([#2229](https://github.com/caura-ai/caura/issues/2229)) ([482c0a0](https://github.com/caura-ai/caura/commit/482c0a00ca7a46776728845c53e3997fe3072fe4))
* update sqlalchemy requirement from &lt;2.2,&gt;=2.1.5 to &gt;=2.1.6,&lt;2.2 ([#2232](https://github.com/caura-ai/caura/issues/2232)) ([32135b6](https://github.com/caura-ai/caura/commit/32135b68f40d3de269ee8a47abb07b37029c8459))

## [3.37.3](https://github.com/caura-ai/caura/compare/backend-v3.37.2...backend-v3.37.3) (2026-10-26)


### Bug Fixes

* **core-api:** apply the edit and delete trust gates to memory status changes ([#2223](https://github.com/caura-ai/caura/issues/2223)) ([34c18ae](https://github.com/caura-ai/caura/commit/34c18ae07223f1c8a99559f4c569988153e5ec96))


### Dependencies

* **docker:** bump datadog/serverless-init from `161423d` to `30c3fcf` in /core-storage-api ([#2217](https://github.com/caura-ai/caura/issues/2217)) ([ce841d7](https://github.com/caura-ai/caura/commit/ce841d7fac2174c539f09a608b83c769c4c9183f))

## [3.37.2](https://github.com/caura-ai/caura/compare/backend-v3.37.1...backend-v3.37.2) (2026-10-26)


### Bug Fixes

* **api:** bound request work and payload sizes ([#2222](https://github.com/caura-ai/caura/issues/2222)) ([27f5bd5](https://github.com/caura-ai/caura/commit/27f5bd541c09e50c12edfad4ee3d31f05787094a))


### Dependencies

* **docker:** bump datadog/serverless-init from `161423d` to `30c3fcf` in /core-api ([#2211](https://github.com/caura-ai/caura/issues/2211)) ([b309fd9](https://github.com/caura-ai/caura/commit/b309fd9203ce49516f0ef4e7ebda4353232737c3))
* **docker:** bump datadog/serverless-init from `161423d` to `30c3fcf` in /core-worker ([#2214](https://github.com/caura-ai/caura/issues/2214)) ([48eface](https://github.com/caura-ai/caura/commit/48eface4efa06bd3c87a338b61c2493d795107f9))
* **docker:** bump python from `05cda97` to `a0f5706` in /core-operations ([#2213](https://github.com/caura-ai/caura/issues/2213)) ([956bedc](https://github.com/caura-ai/caura/commit/956bedc96bcb5ab8a7e1102f2591f6853112a002))
* **docker:** bump python from `05cda97` to `a0f5706` in /core-worker ([#2215](https://github.com/caura-ai/caura/issues/2215)) ([bccfdc1](https://github.com/caura-ai/caura/commit/bccfdc150c69d9cc68e138498f29bab1800cce3d))
* update alembic requirement from &lt;2,&gt;=1.20.0 to &gt;=1.20.1,&lt;2 ([#2208](https://github.com/caura-ai/caura/issues/2208)) ([f23c5ca](https://github.com/caura-ai/caura/commit/f23c5ca3ce35f830e1bc35bde2255ed9d76311df))
* update httpx2 requirement from &lt;3,&gt;=2.13.1 to &gt;=2.16.0,&lt;3 ([#2206](https://github.com/caura-ai/caura/issues/2206)) ([a011520](https://github.com/caura-ai/caura/commit/a011520d98e41349acacc0700de50e4dfefb8ea7))
* update openai requirement from &lt;4,&gt;=3.24.0 to &gt;=3.37.0,&lt;4 ([#2207](https://github.com/caura-ai/caura/issues/2207)) ([577e678](https://github.com/caura-ai/caura/commit/577e67824a8e1644ec1746ebf02dba4f2dfd85b3))
* update pydantic-settings requirement from &lt;3,&gt;=2.16.0 to &gt;=2.16.1,&lt;3 ([#2205](https://github.com/caura-ai/caura/issues/2205)) ([4d43093](https://github.com/caura-ai/caura/commit/4d43093e07fc623d3d3b0fec1c3059d7e25cfaed))

## [3.37.1](https://github.com/caura-ai/caura/compare/backend-v3.37.0...backend-v3.37.1) (2026-10-26)


### Dependencies

* **actions:** bump docker/login-action from 4.6.0 to 4.7.0 in the actions group across 1 directory ([#2210](https://github.com/caura-ai/caura/issues/2210)) ([747ad94](https://github.com/caura-ai/caura/commit/747ad94b623fee2497e34de8db508e62e7f43809))
* **docker:** bump datadog/serverless-init from `161423d` to `30c3fcf` in /core-operations ([#2216](https://github.com/caura-ai/caura/issues/2216)) ([f8906ba](https://github.com/caura-ai/caura/commit/f8906ba922f1baa61523f2006f46ad20af7a1047))
* **docker:** bump python from `05cda97` to `a0f5706` in /core-api ([#2212](https://github.com/caura-ai/caura/issues/2212)) ([9784c73](https://github.com/caura-ai/caura/commit/9784c73610c385c5ed9328063070865798790f5b))
* **docker:** bump python from `05cda97` to `a0f5706` in /core-storage-api ([#2218](https://github.com/caura-ai/caura/issues/2218)) ([b70a070](https://github.com/caura-ai/caura/commit/b70a0709d9c3563b7cbfa53bc60bdef6ffaead41))

## [3.37.0](https://github.com/caura-ai/caura/compare/backend-v3.36.3...backend-v3.37.0) (2026-10-25)


### Features

* **core-api:** name the fleet node on each interviewer memory ([#2189](https://github.com/caura-ai/caura/issues/2189)) ([29303b5](https://github.com/caura-ai/caura/commit/29303b5f1111da36d257b42492e6c82a48126009))


### Bug Fixes

* **core-api:** relay settings invalidations over Redis ([#2187](https://github.com/caura-ai/caura/issues/2187)) ([f66feef](https://github.com/caura-ai/caura/commit/f66feef566402b6c34eb1ac9017860ef99e22ea7))


### Dependencies

* **actions:** bump the actions group with 4 updates ([#2200](https://github.com/caura-ai/caura/issues/2200)) ([3bbafe9](https://github.com/caura-ai/caura/commit/3bbafe9351cf125f955c85db617294419540d553))
* **release:** bump setuptools from 84.0.0 to 84.2.1 in /.github/pypi-build in the pypi-build-minor-patch group ([#2194](https://github.com/caura-ai/caura/issues/2194)) ([5ec53ba](https://github.com/caura-ai/caura/commit/5ec53ba98b763de734dc485d02720832f91958b6))
* update google-cloud-aiplatform requirement from &lt;3,&gt;=2.2.0 to &gt;=2.6.0,&lt;3 ([#2197](https://github.com/caura-ai/caura/issues/2197)) ([bb07df0](https://github.com/caura-ai/caura/commit/bb07df0ec3cf7c923d11189ddc9009e2c8319afc))
* update google-genai requirement from &gt;=2.31.0 to &gt;=2.32.0 ([#2195](https://github.com/caura-ai/caura/issues/2195)) ([b9f3b72](https://github.com/caura-ai/caura/commit/b9f3b720af0e4bd035660d573bf6a71a268391da))
* update markdown-it-py requirement from &lt;5,&gt;=4.0 to &gt;=4.2.0,&lt;5 ([#2199](https://github.com/caura-ai/caura/issues/2199)) ([7413efe](https://github.com/caura-ai/caura/commit/7413efe803a921e9e05d1d548e4f0c168fbbbffd))
* update tiktoken requirement from &lt;1,&gt;=0.10 to &gt;=0.14.0,&lt;1 ([#2196](https://github.com/caura-ai/caura/issues/2196)) ([e0ebbf6](https://github.com/caura-ai/caura/commit/e0ebbf6308daeb7224dcc369fe7a5327d935e38a))


### Documentation

* **api:** name every MCP tool in the surface ownership charter ([#2186](https://github.com/caura-ai/caura/issues/2186)) ([fe5970e](https://github.com/caura-ai/caura/commit/fe5970e90bfdd147004f8085cb145690e7bbeef8))

## [3.36.3](https://github.com/caura-ai/caura/compare/backend-v3.36.2...backend-v3.36.3) (2026-10-25)


### Bug Fixes

* **core-api:** standalone body guard picks the route the router picks ([#2183](https://github.com/caura-ai/caura/issues/2183)) ([9698a95](https://github.com/caura-ai/caura/commit/9698a9590bc490418ebebdcf3a39845a9c2760ec))
* **packaging:** ship LICENSE in every remaining client package ([#2184](https://github.com/caura-ai/caura/issues/2184)) ([c05afe6](https://github.com/caura-ai/caura/commit/c05afe6b9b07606e3d57922cd12100ea7b466d8d))


### Documentation

* **skill:** name the read-scope default per tool and transport ([#2185](https://github.com/caura-ai/caura/issues/2185)) ([87643c7](https://github.com/caura-ai/caura/commit/87643c72f7e4820c1378093aecb83102983ff6e6))

## [3.36.2](https://github.com/caura-ai/caura/compare/backend-v3.36.1...backend-v3.36.2) (2026-10-24)


### Bug Fixes

* **reports:** leave out the whole-corpus recall share when storage predates it (Prism v2 N128) ([#2181](https://github.com/caura-ai/caura/issues/2181)) ([79b3d71](https://github.com/caura-ai/caura/commit/79b3d71f802905ffd0e644868ebc8b1304804c70))

## [3.36.1](https://github.com/caura-ai/caura/compare/backend-v3.36.0...backend-v3.36.1) (2026-10-23)


### Documentation

* **client-python:** document opt-in retries ([#2178](https://github.com/caura-ai/caura/issues/2178)) ([733c529](https://github.com/caura-ai/caura/commit/733c529e0148f91326d91fec08702565af6145c8))

## [3.36.0](https://github.com/caura-ai/caura/compare/backend-v3.35.11...backend-v3.36.0) (2026-10-23)


### Features

* **client-python:** safe opt-in retries for transient API errors ([#2020](https://github.com/caura-ai/caura/issues/2020)) ([1da9356](https://github.com/caura-ai/caura/commit/1da9356fbc7d35e470af09ff61cc5dfba85eac58))


### Bug Fixes

* **clients:** explain ignored insecure HTTP env settings without weakening safety gate ([#2026](https://github.com/caura-ai/caura/issues/2026)) ([b748725](https://github.com/caura-ai/caura/commit/b748725d8d9226de3dd07b5db60473fc67e4032c))
* **collaboration:** use UTF-8 for persisted files and enforce encoding ([#2120](https://github.com/caura-ai/caura/issues/2120)) ([#2173](https://github.com/caura-ai/caura/issues/2173)) ([de771dc](https://github.com/caura-ai/caura/commit/de771dca805c9a3493354e772872075551789ad0))
* **packaging:** ship Apache-2.0 LICENSE in npm SDK alias ([#2021](https://github.com/caura-ai/caura/issues/2021)) ([3d8b561](https://github.com/caura-ai/caura/commit/3d8b56156bb264117cef24f8e50eedd63b9901e8))


### Documentation

* fix stale caura_manage op list and moved document_repository path ([#2088](https://github.com/caura-ai/caura/issues/2088)) ([cdab0d0](https://github.com/caura-ai/caura/commit/cdab0d046aeb0fa494a26348fd0b9870b3565e08))
* list telemetry.md in the docs index ([#2114](https://github.com/caura-ai/caura/issues/2114)) ([714d282](https://github.com/caura-ai/caura/commit/714d28244f388d6129421e547fcb3d935b3fe0ee))

## [3.35.11](https://github.com/caura-ai/caura/compare/backend-v3.35.10...backend-v3.35.11) (2026-10-23)


### Bug Fixes

* **clients:** raise CauraError when write() gets a non-object 2xx body ([#2144](https://github.com/caura-ai/caura/issues/2144)) ([b984c14](https://github.com/caura-ai/caura/commit/b984c1421acff15b2f9de79dc99c65908dcc0f83))
* **core-api:** key refusals say who makes keys (Prism v2 R3) ([#2170](https://github.com/caura-ai/caura/issues/2170)) ([4b0514f](https://github.com/caura-ai/caura/commit/4b0514f5174cf1512e43346eea43e26b19189e25))


### Code Refactoring

* share one first-step wait between shutdown and tests ([#2175](https://github.com/caura-ai/caura/issues/2175)) ([6f0bd75](https://github.com/caura-ai/caura/commit/6f0bd75245f309d2d3ade1eacab6dcc07ad9dd2f))

## [3.35.10](https://github.com/caura-ai/caura/compare/backend-v3.35.9...backend-v3.35.10) (2026-10-23)


### Dependencies

* lock mako 1.4.3 and drop the scan's last accepted advisory ([#2167](https://github.com/caura-ai/caura/issues/2167)) ([3e0a81f](https://github.com/caura-ai/caura/commit/3e0a81f5c8916ca3d0210ed9d0d05db980b98061))

## [3.35.9](https://github.com/caura-ai/caura/compare/backend-v3.35.8...backend-v3.35.9) (2026-10-23)


### Bug Fixes

* **core-api:** stop requiring JWT_SECRET, which nothing reads ([#2161](https://github.com/caura-ai/caura/issues/2161)) ([01c4e18](https://github.com/caura-ai/caura/commit/01c4e18e2d5c0fad33f8483f7ae4b439180023c4))


### Performance

* **core-api:** parse and chunk ingest previews off the event loop ([#2162](https://github.com/caura-ai/caura/issues/2162)) ([a823149](https://github.com/caura-ai/caura/commit/a8231498f0095b21b5bb59df0ecfdd43e30b9d41))
* **core-api:** split oversized paragraphs in linear time ([#2158](https://github.com/caura-ai/caura/issues/2158)) ([0cb737b](https://github.com/caura-ai/caura/commit/0cb737b800a135b4ca40788e1193a56c96b33b35))


### Dependencies

* bump opentelemetry-api to 1.45.1 for CVE-2026-114603 ([#2166](https://github.com/caura-ai/caura/issues/2166)) ([3714851](https://github.com/caura-ai/caura/commit/3714851a2928e1a114c22d80b567773ab74a0de1))

## [3.35.8](https://github.com/caura-ai/caura/compare/backend-v3.35.7...backend-v3.35.8) (2026-10-22)


### Bug Fixes

* **core-api:** drop the dead super-admin JWT check and python-jose ([#2154](https://github.com/caura-ai/caura/issues/2154)) ([9285430](https://github.com/caura-ai/caura/commit/9285430b57fcb6670fc31122702bbd364a325f95))

## [3.35.7](https://github.com/caura-ai/caura/compare/backend-v3.35.6...backend-v3.35.7) (2026-10-22)


### Bug Fixes

* **auth:** tell a person with a read-only role about the role, not a key (Prism v2 N024) ([#2152](https://github.com/caura-ai/caura/issues/2152)) ([c581890](https://github.com/caura-ai/caura/commit/c58189060e0bf1e8c62127200a4cf4ec6117c914))

## [3.35.6](https://github.com/caura-ai/caura/compare/backend-v3.35.5...backend-v3.35.6) (2026-10-22)


### Bug Fixes

* **reports:** leave outdated rows out of the whole-corpus recall share (Prism v2 N034) ([#2150](https://github.com/caura-ai/caura/issues/2150)) ([13f444c](https://github.com/caura-ai/caura/commit/13f444cdc5eb1c5c982bca09bbae1fe2f056be3d))

## [3.35.5](https://github.com/caura-ai/caura/compare/backend-v3.35.4...backend-v3.35.5) (2026-10-22)


### Bug Fixes

* **release:** let the collaboration clients release past 0.3.0 ([#2148](https://github.com/caura-ai/caura/issues/2148)) ([d3bbc23](https://github.com/caura-ai/caura/commit/d3bbc23bcc2a3306533b56b36d29fecb051e5f06))

## [3.35.4](https://github.com/caura-ai/caura/compare/backend-v3.35.3...backend-v3.35.4) (2026-10-21)


### Bug Fixes

* **collaboration:** raise PlatformError on unexpected response bodies ([#2119](https://github.com/caura-ai/caura/issues/2119)) ([#2130](https://github.com/caura-ai/caura/issues/2130)) ([6e86ae6](https://github.com/caura-ai/caura/commit/6e86ae63adb1cf5784690739269df7b4b9f6cd68))
* **collaboration:** refuse a malformed settings file instead of crashing in install_hooks ([#2128](https://github.com/caura-ai/caura/issues/2128)) ([ac27f75](https://github.com/caura-ai/caura/commit/ac27f752506f82959ada5f63dc59c2bbc760f0d6))

## [3.35.3](https://github.com/caura-ai/caura/compare/backend-v3.35.2...backend-v3.35.3) (2026-10-21)


### Dependencies

* **clients:** update ruff requirement from &lt;0.17,&gt;=0.15.4 to &gt;=0.15.4,&lt;0.18 in /clients/python ([#2099](https://github.com/caura-ai/caura/issues/2099)) ([49afd37](https://github.com/caura-ai/caura/commit/49afd37b3c2701d74a8d5fe3e45b9746eb85d112))
* **plugin:** bump @types/node from 26.6.4 to 26.6.5 in /plugin in the npm-minor-patch group across 1 directory ([#2097](https://github.com/caura-ai/caura/issues/2097)) ([624334a](https://github.com/caura-ai/caura/commit/624334aa6879d73a6c6fbe0db87dee79538d3a0c))
* update sentry-sdk requirement from &lt;3,&gt;=2.71.0 to &gt;=2.72.0,&lt;3 ([#2136](https://github.com/caura-ai/caura/issues/2136)) ([6e30816](https://github.com/caura-ai/caura/commit/6e308162a81f9e9920403383f1eb8535e1a5223f))

## [3.35.2](https://github.com/caura-ai/caura/compare/backend-v3.35.1...backend-v3.35.2) (2026-10-21)


### Dependencies

* update sqlalchemy requirement from &lt;2.2,&gt;=2.0.52 to &gt;=2.1.5,&lt;2.2 ([#2135](https://github.com/caura-ai/caura/issues/2135)) ([95dd14e](https://github.com/caura-ai/caura/commit/95dd14e2a785f43b763db40d4133fb896c6c9996))

## [3.35.1](https://github.com/caura-ai/caura/compare/backend-v3.35.0...backend-v3.35.1) (2026-10-21)


### Bug Fixes

* **collaboration:** reconnect when the live stream sends a bad frame ([#2141](https://github.com/caura-ai/caura/issues/2141)) ([133ce6f](https://github.com/caura-ai/caura/commit/133ce6ff7386abd18ce3a907872de06bfa8b1cf4))


### Dependencies

* update asyncpg requirement from &lt;1,&gt;=0.30 to &gt;=0.32.0,&lt;1 ([#2101](https://github.com/caura-ai/caura/issues/2101)) ([9dfad09](https://github.com/caura-ai/caura/commit/9dfad09efa9ceda90527092c9f0da42d762b7916))
* update google-genai requirement from &gt;=2.28.0 to &gt;=2.31.0 ([#2137](https://github.com/caura-ai/caura/issues/2137)) ([b83e985](https://github.com/caura-ai/caura/commit/b83e985985eb1bf259f73dec30b59afccbc3311d))

## [3.35.0](https://github.com/caura-ai/caura/compare/backend-v3.34.10...backend-v3.35.0) (2026-10-21)


### Features

* **events:** prepare isolated broadcast subscription projects ([#2139](https://github.com/caura-ai/caura/issues/2139)) ([0429c5a](https://github.com/caura-ai/caura/commit/0429c5ab94b5b764e8cfc1d41ca02c8fcc7eea95))


### Dependencies

* update cachetools requirement from &lt;8,&gt;=7.2.1 to &gt;=7.2.3,&lt;8 ([#2138](https://github.com/caura-ai/caura/issues/2138)) ([118b987](https://github.com/caura-ai/caura/commit/118b987269817e5300756235c0454c025d2db0ac))

## [3.34.10](https://github.com/caura-ai/caura/compare/backend-v3.34.9...backend-v3.34.10) (2026-10-21)


### Dependencies

* **clients:** bump certifi and pyjwt in the collaboration lock ([#2133](https://github.com/caura-ai/caura/issues/2133)) ([43456cf](https://github.com/caura-ai/caura/commit/43456cf018c032438028ab2fd190c8fd824b6d9d))
* update certifi and include indirect dependency updates ([#2131](https://github.com/caura-ai/caura/issues/2131)) ([540540f](https://github.com/caura-ai/caura/commit/540540fea4d00966c740ec21282134debb006f9a))

## [3.34.9](https://github.com/caura-ai/caura/compare/backend-v3.34.8...backend-v3.34.9) (2026-10-20)


### Bug Fixes

* **ci:** the dependency scan reads OSV, so GitHub advisories reach it ([#2127](https://github.com/caura-ai/caura/issues/2127)) ([f9f7896](https://github.com/caura-ai/caura/commit/f9f7896c813059e67a4ff4e14efeffd495fc922d))


### Dependencies

* update pydantic-settings requirement from &lt;3,&gt;=2.15.0 to &gt;=2.16.0,&lt;3 ([#2103](https://github.com/caura-ai/caura/issues/2103)) ([898e0de](https://github.com/caura-ai/caura/commit/898e0deac6af74daf26b0127ed2131300eb18348))
* update python-multipart requirement from &lt;1,&gt;=0.0.20 to &gt;=0.0.32,&lt;1 ([#2102](https://github.com/caura-ai/caura/issues/2102)) ([b9f6e8c](https://github.com/caura-ai/caura/commit/b9f6e8c7bb6e29c1ac29925f7c3681b0c36f4089))

## [3.34.8](https://github.com/caura-ai/caura/compare/backend-v3.34.7...backend-v3.34.8) (2026-10-20)


### Bug Fixes

* **ci:** isolate enterprise staging notification credentials ([#2125](https://github.com/caura-ai/caura/issues/2125)) ([2086c93](https://github.com/caura-ai/caura/commit/2086c931eee163e492182410ae0e5b69798cee86))


### Dependencies

* **actions:** bump the actions group with 5 updates ([#2106](https://github.com/caura-ai/caura/issues/2106)) ([3743218](https://github.com/caura-ai/caura/commit/3743218228dd49a85e8fec76a8f1bdb0a333cbcd))
* update pysbd requirement from &lt;1,&gt;=0.3 to &gt;=0.3.4,&lt;1 ([#2104](https://github.com/caura-ai/caura/issues/2104)) ([6f75820](https://github.com/caura-ai/caura/commit/6f758203017665bc21c376736e8a933bfc4cd1db))

## [3.34.7](https://github.com/caura-ai/caura/compare/backend-v3.34.6...backend-v3.34.7) (2026-10-20)


### Dependencies

* **clients:** bump the clients-npm-minor-patch group across 1 directory with 2 updates ([#2107](https://github.com/caura-ai/caura/issues/2107)) ([a2a807f](https://github.com/caura-ai/caura/commit/a2a807f828beda9bdd394e533463df85fc1651ef))


### Documentation

* **geo:** add agent fleet memory discovery guide ([#2112](https://github.com/caura-ai/caura/issues/2112)) ([0e32a5a](https://github.com/caura-ai/caura/commit/0e32a5a0e3302b78b3e4bb3a72cae473befaa1ba))

## [3.34.6](https://github.com/caura-ai/caura/compare/backend-v3.34.5...backend-v3.34.6) (2026-10-20)


### Bug Fixes

* **clients:** keep stats() and Retry-After inside the error contract ([#2116](https://github.com/caura-ai/caura/issues/2116)) ([f796a6c](https://github.com/caura-ai/caura/commit/f796a6cc2b8a19a5d8e1980ee75d7990d199f7cd))
* **collaboration:** install the join client from main, not a deleted branch ([#2111](https://github.com/caura-ai/caura/issues/2111)) ([8d439c3](https://github.com/caura-ai/caura/commit/8d439c3cd0b3102fd90e650cc1be2272638b4730))
* **field:** bound memory-map builds and see edits in its cache ([#2110](https://github.com/caura-ai/caura/issues/2110)) ([c222908](https://github.com/caura-ai/caura/commit/c222908fbb7a984bc7740801f62f23c5f33f31d5))

## [3.34.5](https://github.com/caura-ai/caura/compare/backend-v3.34.4...backend-v3.34.5) (2026-10-18)


### Bug Fixes

* **storage:** merge duplicate entities and build the natural-key index (O24) ([#2095](https://github.com/caura-ai/caura/issues/2095)) ([396c13e](https://github.com/caura-ai/caura/commit/396c13e2e89b467355ef89f24a700a2ffce02aea))

## [3.34.4](https://github.com/caura-ai/caura/compare/backend-v3.34.3...backend-v3.34.4) (2026-10-17)


### Bug Fixes

* **reports:** keep org reports up when one tenant's agent list fails ([#2094](https://github.com/caura-ai/caura/issues/2094)) ([bb77105](https://github.com/caura-ai/caura/commit/bb77105d68ba6f130ef015e5307eb8a7862cb934))


### Dependencies

* update pydantic requirement from &lt;3,&gt;=2.13.5 to &gt;=2.14.1,&lt;3 ([#2045](https://github.com/caura-ai/caura/issues/2045)) ([3ea743a](https://github.com/caura-ai/caura/commit/3ea743a4f9d2da4a5d0ee49fc1dc001a489fcb75))


### Documentation

* point README, client and skill text at current app places ([#2093](https://github.com/caura-ai/caura/issues/2093)) ([8f4e2fa](https://github.com/caura-ai/caura/commit/8f4e2fa4fe4517c6ba64d7e75e0b809885f4d08f))

## [3.34.3](https://github.com/caura-ai/caura/compare/backend-v3.34.2...backend-v3.34.3) (2026-10-16)


### Dependencies

* bump jsonschema from 4.25.1 to 4.26.0 in the pip-minor-patch group across 1 directory ([#2044](https://github.com/caura-ai/caura/issues/2044)) ([22f33ea](https://github.com/caura-ai/caura/commit/22f33eaac70af2c2e82eed45c6aa90bf1de69083))
* update fastapi requirement from &lt;1,&gt;=0.141.1 to &gt;=0.143.0,&lt;1 ([#2046](https://github.com/caura-ai/caura/issues/2046)) ([ec959ca](https://github.com/caura-ai/caura/commit/ec959ca33db27807a83ef496a60c6de600223877))

## [3.34.2](https://github.com/caura-ai/caura/compare/backend-v3.34.1...backend-v3.34.2) (2026-10-16)


### Bug Fixes

* **auth:** read-only refusals name their cause and stop offering deletes ([#2084](https://github.com/caura-ai/caura/issues/2084)) ([7667d67](https://github.com/caura-ai/caura/commit/7667d6741c60cc071cee87d8921aa239e5be3897))
* **memories:** stats and filtered delete honour the list's filters ([#2086](https://github.com/caura-ai/caura/issues/2086)) ([18b517e](https://github.com/caura-ai/caura/commit/18b517efd55d9b64e570839584ac79e08aebd5a3))
* **reports:** add recalled-in-window share over the whole durable corpus ([#2089](https://github.com/caura-ai/caura/issues/2089)) ([6503be5](https://github.com/caura-ai/caura/commit/6503be51f869d5cb98102c05e904d0e55938f0cf))


### Documentation

* **evidence:** say the LoCoMo harness repository is not public yet ([#2085](https://github.com/caura-ai/caura/issues/2085)) ([cd91be5](https://github.com/caura-ai/caura/commit/cd91be53e709163f37bd9ecb5f5165ab5da9742e))
* point stale dashboard paths at the current Caura app ([#2090](https://github.com/caura-ai/caura/issues/2090)) ([3e6d509](https://github.com/caura-ai/caura/commit/3e6d5095549d4dd558499ce7f685a964f6493c7c))

## [3.34.1](https://github.com/caura-ai/caura/compare/backend-v3.34.0...backend-v3.34.1) (2026-10-15)


### Bug Fixes

* **storage:** cap scored-search with a statement_timeout ([#2081](https://github.com/caura-ai/caura/issues/2081)) ([a220a7b](https://github.com/caura-ai/caura/commit/a220a7bdf64b248d04ed955ef1929717be3ef00c))

## [3.34.0](https://github.com/caura-ai/caura/compare/backend-v3.33.2...backend-v3.34.0) (2026-10-13)


### Features

* **storage:** split the entities the old nightly merge collapsed (H-05) ([#2078](https://github.com/caura-ai/caura/issues/2078)) ([6a7a2cb](https://github.com/caura-ai/caura/commit/6a7a2cbbaf12dbc040b29444c550f7def17a7ac0))


### Dependencies

* update cachetools requirement from &lt;8,&gt;=7.2.0 to &gt;=7.2.1,&lt;8 ([#2048](https://github.com/caura-ai/caura/issues/2048)) ([34b2acc](https://github.com/caura-ai/caura/commit/34b2acc0a2759f76411b70736402e04831e31ff3))
* update pgvector requirement from &lt;1,&gt;=0.5.0 to &gt;=0.5.1,&lt;1 ([#2047](https://github.com/caura-ai/caura/issues/2047)) ([e4e1d6a](https://github.com/caura-ai/caura/commit/e4e1d6ab2f4edd7e806a7e73c9e1cd076479accb))

## [3.33.2](https://github.com/caura-ai/caura/compare/backend-v3.33.1...backend-v3.33.2) (2026-10-13)


### Dependencies

* **actions:** bump the actions group across 1 directory with 5 updates ([#2049](https://github.com/caura-ai/caura/issues/2049)) ([69d76fe](https://github.com/caura-ai/caura/commit/69d76fe829a887bed688aa8431569e18d14e25d8))

## [3.33.1](https://github.com/caura-ai/caura/compare/backend-v3.33.0...backend-v3.33.1) (2026-10-13)


### Bug Fixes

* **mcp:** enforce verified license and organization entitlement reasons ([#2073](https://github.com/caura-ai/caura/issues/2073)) ([27c116c](https://github.com/caura-ai/caura/commit/27c116c9ffe1aaeffb10b713842db826c676f32e))
* **plugin:** a revoked agent stops instead of falling back to the tenant key (L-79) ([#2074](https://github.com/caura-ai/caura/issues/2074)) ([db7feca](https://github.com/caura-ai/caura/commit/db7feca4179d07beac0e49bfe47b4daf8f9ce71f))


### Code Refactoring

* enrichment events drop current_content_only (O20) ([#2066](https://github.com/caura-ai/caura/issues/2066)) ([6084cac](https://github.com/caura-ai/caura/commit/6084cacb0c935841f7f6848720fd7db71ee10e75))

## [3.33.0](https://github.com/caura-ai/caura/compare/backend-v3.32.0...backend-v3.33.0) (2026-10-13)


### Features

* memory map, usage metering and value metering — GET /memories/field, /spend and /value ([#2071](https://github.com/caura-ai/caura/issues/2071)) ([da9fc57](https://github.com/caura-ai/caura/commit/da9fc57796a4588ffc428670f9159653d109f481))


### Documentation

* **skill:** three lessons from real agents — a miss isn't proof, don't save found-nothing, leave memory_type to the server ([#2068](https://github.com/caura-ai/caura/issues/2068)) ([f6e7578](https://github.com/caura-ai/caura/commit/f6e75788b458dfa9bbca7e5e3d23528e12861cec))

## [3.32.0](https://github.com/caura-ai/caura/compare/backend-v3.31.0...backend-v3.32.0) (2026-10-13)


### Features

* **clients:** add stats() to the Python and TypeScript clients ([#2035](https://github.com/caura-ai/caura/issues/2035)) ([cce0602](https://github.com/caura-ai/caura/commit/cce0602022d3b4fa35f6b5913bb7db103d450da4))

## [3.31.0](https://github.com/caura-ai/caura/compare/backend-v3.30.14...backend-v3.31.0) (2026-10-13)


### Features

* a backfill marks text-mined cross-links as extraction's (O13) ([#2064](https://github.com/caura-ai/caura/issues/2064)) ([606cbe1](https://github.com/caura-ai/caura/commit/606cbe17c16a68c345caf1ced9f9eda8e3d67695))

## [3.30.14](https://github.com/caura-ai/caura/compare/backend-v3.30.13...backend-v3.30.14) (2026-10-12)


### Bug Fixes

* every enrichment run lands only on its text (O19) ([#2062](https://github.com/caura-ai/caura/issues/2062)) ([900fae8](https://github.com/caura-ai/caura/commit/900fae86426e38fda6e6fe6ec0d499c6cd820853))

## [3.30.13](https://github.com/caura-ai/caura/compare/backend-v3.30.12...backend-v3.30.13) (2026-10-12)


### Bug Fixes

* an edit's deferred enrichment lands only on its text (O16) ([#2060](https://github.com/caura-ai/caura/issues/2060)) ([d094098](https://github.com/caura-ai/caura/commit/d094098cc913bcb61f1c15b35ddb49b769c16cc6))

## [3.30.12](https://github.com/caura-ai/caura/compare/backend-v3.30.11...backend-v3.30.12) (2026-10-12)


### Bug Fixes

* the root SQLAlchemy cap follows the services to 2.1 (L-166) ([#2058](https://github.com/caura-ai/caura/issues/2058)) ([cd76a3a](https://github.com/caura-ai/caura/commit/cd76a3ae547bb57f1c067e62236656d700842e90))


### Dependencies

* bump the uv-minor-patch group across 4 directories with 9 updates ([#2050](https://github.com/caura-ai/caura/issues/2050)) ([64db83d](https://github.com/caura-ai/caura/commit/64db83d4d29755a060db2cdc05b9af41462ee509))

## [3.30.11](https://github.com/caura-ai/caura/compare/backend-v3.30.10...backend-v3.30.11) (2026-10-12)


### Bug Fixes

* entity names are embedded only when they need a vector (L-181) ([#2055](https://github.com/caura-ai/caura/issues/2055)) ([7a152c7](https://github.com/caura-ai/caura/commit/7a152c7bd0698a214f75a627c8f130aa8baf269f))
* the graph and the agent list are capped, and say so (L-176, L-186) ([#2056](https://github.com/caura-ai/caura/issues/2056)) ([3ca7ebb](https://github.com/caura-ai/caura/commit/3ca7ebb18859226dadfa1ddd01a9f6f30ff8d35d))


### Dependencies

* bump types-croniter from 6.2.4.20260711 to 6.2.4.20261006 in /core-api ([#2052](https://github.com/caura-ai/caura/issues/2052)) ([6aa7d5e](https://github.com/caura-ai/caura/commit/6aa7d5ef56097a240d9ec245d0b87c9c9eb88d51))
* update sqlalchemy[asyncio] requirement from &lt;2.1,&gt;=2.0 to &gt;=2.0,&lt;2.2 in /core-api ([#2051](https://github.com/caura-ai/caura/issues/2051)) ([24ccd65](https://github.com/caura-ai/caura/commit/24ccd65cf17e1ec6a13f07c9d82170c7b67b78e3))

## [3.30.10](https://github.com/caura-ai/caura/compare/backend-v3.30.9...backend-v3.30.10) (2026-10-12)


### Bug Fixes

* shipped code with no caller is gone (B38) ([#2042](https://github.com/caura-ai/caura/issues/2042)) ([ae79c13](https://github.com/caura-ai/caura/commit/ae79c137e03b4d94694dbb1b38ad9587ed3ee8d0))

## [3.30.9](https://github.com/caura-ai/caura/compare/backend-v3.30.8...backend-v3.30.9) (2026-10-11)


### Bug Fixes

* Forge and the skills inbox keep their contracts (B32) ([#2039](https://github.com/caura-ai/caura/issues/2039)) ([90796fb](https://github.com/caura-ai/caura/commit/90796fb1d5b2459a0d4b35efa5f79b95408e8f98))

## [3.30.8](https://github.com/caura-ai/caura/compare/backend-v3.30.7...backend-v3.30.8) (2026-10-11)


### Bug Fixes

* install and operator tooling keep their contracts (B34) ([#2037](https://github.com/caura-ai/caura/issues/2037)) ([31bd7a9](https://github.com/caura-ai/caura/commit/31bd7a92f279df1e8a698f72df41d69360a1df91))

## [3.30.7](https://github.com/caura-ai/caura/compare/backend-v3.30.6...backend-v3.30.7) (2026-10-11)


### Bug Fixes

* a bulk item's null weight gets the column default (L-97) ([#2036](https://github.com/caura-ai/caura/issues/2036)) ([25bc89e](https://github.com/caura-ai/caura/commit/25bc89ee4712fb67ce108338612a174c2c9bcc47))
* **client-python:** raise CauraAPIError for non-JSON 2xx bodies ([#2013](https://github.com/caura-ai/caura/issues/2013)) ([d6580f7](https://github.com/caura-ai/caura/commit/d6580f765a964a7b686d73b9abedc672301aad94))
* **client-typescript:** raise CauraApiError for a non-JSON 2xx body ([#2014](https://github.com/caura-ai/caura/issues/2014)) ([9ba140d](https://github.com/caura-ai/caura/commit/9ba140ddeec4837f3636a3fe858ce107030e4b12))
* **clients:** parse HTTP-date Retry-After values ([#2010](https://github.com/caura-ai/caura/issues/2010)) ([f575803](https://github.com/caura-ai/caura/commit/f575803feaeb3f08771e134bd2aa57bd5a8db842))
* **events:** type pull_executor concretely in _hold_leases ([#1596](https://github.com/caura-ai/caura/issues/1596)) ([#1698](https://github.com/caura-ai/caura/issues/1698)) ([45dff80](https://github.com/caura-ai/caura/commit/45dff808bc39391d41277c29a20817ff7f08e47f))
* **release:** keep the core-operations version in sync ([#1717](https://github.com/caura-ai/caura/issues/1717)) ([96a7907](https://github.com/caura-ai/caura/commit/96a790739c66f54efd9aa5e8194645a78fcfa9b1))
* storage answers for the database it has (B28) ([#2033](https://github.com/caura-ai/caura/issues/2033)) ([67a0a57](https://github.com/caura-ai/caura/commit/67a0a579660dd69159a995257ac672f30ea527b0))

## [3.30.6](https://github.com/caura-ai/caura/compare/backend-v3.30.5...backend-v3.30.6) (2026-10-11)


### Bug Fixes

* idempotency keys replay what they promise (B31) ([#2031](https://github.com/caura-ai/caura/issues/2031)) ([0d2a7a1](https://github.com/caura-ai/caura/commit/0d2a7a17e0506072796d82b4d91403bbf605b91f))

## [3.30.5](https://github.com/caura-ai/caura/compare/backend-v3.30.4...backend-v3.30.5) (2026-10-11)


### Bug Fixes

* memory writes keep their own record straight (B37/B40) ([#2029](https://github.com/caura-ai/caura/issues/2029)) ([f43a79a](https://github.com/caura-ai/caura/commit/f43a79adf595f399d6c58a5a244a66e86b3290a6))

## [3.30.4](https://github.com/caura-ai/caura/compare/backend-v3.30.3...backend-v3.30.4) (2026-10-11)


### Bug Fixes

* B26 REST reads answer as their MCP twins ([#2023](https://github.com/caura-ai/caura/issues/2023)) ([eac35f2](https://github.com/caura-ai/caura/commit/eac35f2998a49ba463cbaa0810b59199c254cc3b))
* B26 REST writes answer as their MCP twins ([#2024](https://github.com/caura-ai/caura/issues/2024)) ([750cc4d](https://github.com/caura-ai/caura/commit/750cc4d3111d6a6d49246749d53215693c85103e))
* MCP manifests list the codes tools pass through (L-138) ([#2028](https://github.com/caura-ai/caura/issues/2028)) ([85e21a5](https://github.com/caura-ai/caura/commit/85e21a5820204235cc450c1f0f2aeea601f216d6))


### Dependencies

* **clients:** bump @types/node from 26.6.2 to 26.6.4 in /clients/typescript in the clients-npm-minor-patch group across 1 directory ([#1848](https://github.com/caura-ai/caura/issues/1848)) ([63e0ed8](https://github.com/caura-ai/caura/commit/63e0ed82723218693730415426abb491dd3cf4a0))
* update cryptography requirement from &gt;=50.0.1 to &gt;=50.0.2 ([#1844](https://github.com/caura-ai/caura/issues/1844)) ([cfc29e7](https://github.com/caura-ai/caura/commit/cfc29e7e8f7d352709bf6858c3fdcb2f8a1de4e3))

## [3.30.3](https://github.com/caura-ai/caura/compare/backend-v3.30.2...backend-v3.30.3) (2026-10-10)


### Dependencies

* **docker:** bump datadog/serverless-init from `f494334` to `161423d` in /core-api ([#1849](https://github.com/caura-ai/caura/issues/1849)) ([1cd552b](https://github.com/caura-ai/caura/commit/1cd552b5cc98bd07763bdd5b447d3921c7e0770d))

## [3.30.2](https://github.com/caura-ai/caura/compare/backend-v3.30.1...backend-v3.30.2) (2026-10-10)


### Bug Fixes

* B27 configuration and provider failure handling ([#2019](https://github.com/caura-ai/caura/issues/2019)) ([cecb5ca](https://github.com/caura-ai/caura/commit/cecb5cae439fa59656ca31c645b46a20b47ac455))

## [3.30.1](https://github.com/caura-ai/caura/compare/backend-v3.30.0...backend-v3.30.1) (2026-10-09)


### Bug Fixes

* B41 recheck defects (L-229, L-224, L-223) ([#2017](https://github.com/caura-ai/caura/issues/2017)) ([0779ad3](https://github.com/caura-ai/caura/commit/0779ad30a2f58beed1af7fe8b013646bb936176e))
* **plugin:** plugin batch (B36, L-163, L-199) ([#2018](https://github.com/caura-ai/caura/issues/2018)) ([07e8b0d](https://github.com/caura-ai/caura/commit/07e8b0deabcbaf4ac943993c36a02133e1f40750))


### Dependencies

* update google-genai requirement from &gt;=2.23.0 to &gt;=2.28.0 ([#1981](https://github.com/caura-ai/caura/issues/1981)) ([24bd278](https://github.com/caura-ai/caura/commit/24bd278990471bbad788ef31a22e5d2a6ff1d35c))
* update httpx2 requirement from &lt;3,&gt;=2 to &gt;=2.13.1,&lt;3 ([#1750](https://github.com/caura-ai/caura/issues/1750)) ([018a3e5](https://github.com/caura-ai/caura/commit/018a3e52f653b855a94253162000716d16059b8c))
* update openai requirement from &lt;4,&gt;=3 to &gt;=3.24.0,&lt;4 ([#1982](https://github.com/caura-ai/caura/issues/1982)) ([c7e688f](https://github.com/caura-ai/caura/commit/c7e688f35f220873af3b41db9ff598c0467a0700))

## [3.30.0](https://github.com/caura-ai/caura/compare/backend-v3.29.1...backend-v3.30.0) (2026-10-09)


### Features

* **clients:** keep the search envelope and read as an agent ([#2012](https://github.com/caura-ai/caura/issues/2012)) ([f147f61](https://github.com/caura-ai/caura/commit/f147f61722ca7aae046e8eea73c42a887f8b86c1))


### Performance

* **storage:** index the contradiction window and expiry sweep ([#2009](https://github.com/caura-ai/caura/issues/2009)) ([f0818c0](https://github.com/caura-ai/caura/commit/f0818c089aed077d5b66a9cfbc51be770a4307c5))
* **storage:** write a batch of entity links in one transaction ([#2015](https://github.com/caura-ai/caura/issues/2015)) ([419c3bc](https://github.com/caura-ai/caura/commit/419c3bc29f7e3168f3872d57d30c0cbdc92e9ca2))

## [3.29.1](https://github.com/caura-ai/caura/compare/backend-v3.29.0...backend-v3.29.1) (2026-10-08)


### Bug Fixes

* **write:** the write path records what it did, and does less ([#2004](https://github.com/caura-ai/caura/issues/2004)) ([472a3c3](https://github.com/caura-ai/caura/commit/472a3c34d01c37de56f97c90e6651fe6f15a7908))


### Performance

* **agents:** read each request's agent row once ([#2008](https://github.com/caura-ai/caura/issues/2008)) ([85b6d6f](https://github.com/caura-ai/caura/commit/85b6d6fc1bf76640a32a040934dfa55769440c45))
* **storage:** reads load and send no vector their caller drops ([#2006](https://github.com/caura-ai/caura/issues/2006)) ([ef42a3c](https://github.com/caura-ai/caura/commit/ef42a3c1bc2aa358df031e562ebde9318f80a777))


### Dependencies

* **plugin:** bump @types/node from 26.6.1 to 26.6.4 in /plugin in the npm-minor-patch group across 1 directory ([#1748](https://github.com/caura-ai/caura/issues/1748)) ([38305bb](https://github.com/caura-ai/caura/commit/38305bb85b095cd42d2cc2d0d3bcaa75dfbb437d))

## [3.29.0](https://github.com/caura-ai/caura/compare/backend-v3.28.0...backend-v3.29.0) (2026-10-07)


### Features

* **storage:** count a window's held writes and the decisions on them (g4.3) ([#2002](https://github.com/caura-ai/caura/issues/2002)) ([85fb2ee](https://github.com/caura-ai/caura/commit/85fb2ee0b36e9c45a23f97a84a7ffa321ae61ce3))


### Bug Fixes

* **search:** search reads by the rules its contract states ([#2000](https://github.com/caura-ai/caura/issues/2000)) ([1dd8c2e](https://github.com/caura-ai/caura/commit/1dd8c2e8d908fc95add96f63a888c7dcb9061b42))

## [3.28.0](https://github.com/caura-ai/caura/compare/backend-v3.27.1...backend-v3.28.0) (2026-10-07)


### Features

* **entities:** re-run entity extraction for memories that lost it ([#1996](https://github.com/caura-ai/caura/issues/1996)) ([44fa4e4](https://github.com/caura-ai/caura/commit/44fa4e44c8f5ec18db586aac4051bcb38be81d14))


### Bug Fixes

* **api:** REST validates requests and reaches what it writes ([#1997](https://github.com/caura-ai/caura/issues/1997)) ([0ea70e7](https://github.com/caura-ai/caura/commit/0ea70e7f43a00308182fe04e13c77f43f2ed7693))
* **entities:** ask the providers again before settling for the heuristic ([#1992](https://github.com/caura-ai/caura/issues/1992)) ([ea1c018](https://github.com/caura-ai/caura/commit/ea1c018cf85c6ee6fdb1ab9a9c9a91bd660af9b2))
* **entities:** read a queued re-run's memory when its turn comes ([#1999](https://github.com/caura-ai/caura/issues/1999)) ([37d59e5](https://github.com/caura-ai/caura/commit/37d59e55bb29538a2037e33013621d732d0dbba2))
* **mcp:** MCP tools answer as their REST twins do ([#1994](https://github.com/caura-ai/caura/issues/1994)) ([f7a7f88](https://github.com/caura-ai/caura/commit/f7a7f88e5c33eae993a71bf2c51f4d4ba38f3970))


### Documentation

* the docs and skills say what the code does ([#1988](https://github.com/caura-ai/caura/issues/1988)) ([befc128](https://github.com/caura-ai/caura/commit/befc1283781a0899d8a7f357f5ac65bfac1e5282))

## [3.27.1](https://github.com/caura-ai/caura/compare/backend-v3.27.0...backend-v3.27.1) (2026-10-07)


### Bug Fixes

* **ci:** the CI checks and the tests do what they say ([#1987](https://github.com/caura-ai/caura/issues/1987)) ([98040d6](https://github.com/caura-ai/caura/commit/98040d60a9f2ad3d730e60426c0ee9420a3ab686))

## [3.27.0](https://github.com/caura-ai/caura/compare/backend-v3.26.4...backend-v3.27.0) (2026-10-07)


### Features

* **memories:** hold the broker's gate-refused writes for review (g2.5) ([#1985](https://github.com/caura-ai/caura/issues/1985)) ([2892bc9](https://github.com/caura-ai/caura/commit/2892bc93cf1f3a44de96bea14ffb0d7be6854cf3))


### Bug Fixes

* **ci:** check every service lock and build core-worker's image (M-01) ([#1983](https://github.com/caura-ai/caura/issues/1983)) ([54040d8](https://github.com/caura-ai/caura/commit/54040d8823e577b6d3323a4bec816e12014a6563))
* **memories:** decide a write again when the hold changed after it was decided ([#1984](https://github.com/caura-ai/caura/issues/1984)) ([7ce0212](https://github.com/caura-ai/caura/commit/7ce0212e61c430150524a5ce918230c1a901f248))

## [3.26.4](https://github.com/caura-ai/caura/compare/backend-v3.26.3...backend-v3.26.4) (2026-10-07)


### Bug Fixes

* **docker:** the service images pin python and uv by digest (L-67) ([3cf0112](https://github.com/caura-ai/caura/commit/3cf0112789c5ac0d7a5f087990a63702b19f7e95))
* **release:** PyPI packages build in a job without the publish token, from hash-pinned tools (L-235) ([3cf0112](https://github.com/caura-ai/caura/commit/3cf0112789c5ac0d7a5f087990a63702b19f7e95))
* **release:** the PyPI publish steps run a pinned commit, and the npm publish installs its lockfile (L-64) ([3cf0112](https://github.com/caura-ai/caura/commit/3cf0112789c5ac0d7a5f087990a63702b19f7e95))

## [3.26.3](https://github.com/caura-ai/caura/compare/backend-v3.26.2...backend-v3.26.3) (2026-10-07)


### Dependencies

* **docker:** bump datadog/serverless-init from `f494334` to `161423d` in /core-operations ([#1850](https://github.com/caura-ai/caura/issues/1850)) ([5748f05](https://github.com/caura-ai/caura/commit/5748f059c999fb2c3e520c78e0a96b4fe53f20aa))

## [3.26.2](https://github.com/caura-ai/caura/compare/backend-v3.26.1...backend-v3.26.2) (2026-10-07)


### Bug Fixes

* **contradiction:** Path C keeps a memory with no fleet among fleet-less memories (L-147) ([ae5d7e4](https://github.com/caura-ai/caura/commit/ae5d7e472898837e970334c9b26fcd3dd3c2b70e))
* **memories:** contradictions and lineage show only linked memories the caller may read (M-124) ([ae5d7e4](https://github.com/caura-ai/caura/commit/ae5d7e472898837e970334c9b26fcd3dd3c2b70e))
* **memories:** keep a write a person turned down out of every read ([#1975](https://github.com/caura-ai/caura/issues/1975)) ([f0dc968](https://github.com/caura-ai/caura/commit/f0dc968b604aa0ad84f918737dfc61359254b267))


### Dependencies

* **docker:** bump datadog/serverless-init from `f494334` to `161423d` in /core-storage-api ([#1851](https://github.com/caura-ai/caura/issues/1851)) ([ffa0208](https://github.com/caura-ai/caura/commit/ffa02086ec3959cf94bac28eca4719207ec3d9fe))

## [3.26.1](https://github.com/caura-ai/caura/compare/backend-v3.26.0...backend-v3.26.1) (2026-10-07)


### Bug Fixes

* **contradiction:** every unlinked loser is recorded and shown (M-34) ([#1971](https://github.com/caura-ai/caura/issues/1971)) ([b268428](https://github.com/caura-ai/caura/commit/b26842846b060d83f398b79318f647bc071e4e1e))

## [3.26.0](https://github.com/caura-ai/caura/compare/backend-v3.25.2...backend-v3.26.0) (2026-10-07)


### Features

* **memories:** hold a memory for a person's review, list held memories, roll a session back ([#1956](https://github.com/caura-ai/caura/issues/1956)) ([b41dd04](https://github.com/caura-ai/caura/commit/b41dd04f437e143c27a8328c32d62f6e4dab743e))
* **memories:** hold writes from agents below a trust level for review ([#1966](https://github.com/caura-ai/caura/issues/1966)) ([43509ea](https://github.com/caura-ai/caura/commit/43509ea4833cc4559ef803509c0ab4b8f5acc7b3))
* **memories:** keep the broker's rules receipt on its writes ([#1970](https://github.com/caura-ai/caura/issues/1970)) ([e65a22d](https://github.com/caura-ai/caura/commit/e65a22d41f7db2f71e0fceccd156a4c59e5a5b29))
* **memories:** run what a held write skipped when a person releases it ([#1969](https://github.com/caura-ai/caura/issues/1969)) ([f1b3f01](https://github.com/caura-ai/caura/commit/f1b3f017fcca88749a539ef9135fe670ae810943))


### Bug Fixes

* **contradiction:** edits and retraction reach unlinked losers (M-34) ([f0c7068](https://github.com/caura-ai/caura/commit/f0c7068704a3381b19a3dc110293375b6eae4d17))
* **install:** the manual install runs both services (M-71, M-98) ([f0c7068](https://github.com/caura-ai/caura/commit/f0c7068704a3381b19a3dc110293375b6eae4d17))
* **plugin:** remember a failed tenant lookup for 30s (M-69) ([f0c7068](https://github.com/caura-ai/caura/commit/f0c7068704a3381b19a3dc110293375b6eae4d17))
* **plugin:** the default agent writes under the id its heartbeat registers (M-107) ([f2e1b6b](https://github.com/caura-ai/caura/commit/f2e1b6b447a1c13b872d51ade60bba0ab473d19b))
* **scripts:** smoke and gateway scripts call the real API (M-72, M-108) ([f0c7068](https://github.com/caura-ai/caura/commit/f0c7068704a3381b19a3dc110293375b6eae4d17))
* **storage:** drop ix_memories_recall_count so recall bumps can be HOT (M-111) ([#1959](https://github.com/caura-ai/caura/issues/1959)) ([10d1d02](https://github.com/caura-ai/caura/commit/10d1d027f6ebc76a71dc8936b8b0ea300522f707))
* **storage:** fetch each scored-search memory once (M-112) ([f0c7068](https://github.com/caura-ai/caura/commit/f0c7068704a3381b19a3dc110293375b6eae4d17))


### Documentation

* **upgrade:** move a v1 volume's role and database to caura (M-67) ([f2e1b6b](https://github.com/caura-ai/caura/commit/f2e1b6b447a1c13b872d51ade60bba0ab473d19b))

## [3.25.2](https://github.com/caura-ai/caura/compare/backend-v3.25.1...backend-v3.25.2) (2026-10-07)


### Bug Fixes

* **settings:** drop sentinel.fail_on_critical, read by nothing (M-114) ([#1952](https://github.com/caura-ai/caura/issues/1952)) ([07dbe56](https://github.com/caura-ai/caura/commit/07dbe56840aad545fbd2c4dee5a9715277484802))
* **skills-inbox:** let reject roll back an active skill (M-105) ([#1953](https://github.com/caura-ai/caura/issues/1953)) ([d1230d3](https://github.com/caura-ai/caura/commit/d1230d34dbd6b83afcb755f7eb9bdf35cfcb5133))
* **storage:** let document search scan past other tenants (M-61) ([#1957](https://github.com/caura-ai/caura/issues/1957)) ([74080d8](https://github.com/caura-ai/caura/commit/74080d82e94cd3c615cc847fff474ba5781e8434))
* **storage:** let entity ANN lookups scan past other tenants (M-61) ([#1955](https://github.com/caura-ai/caura/issues/1955)) ([9daa109](https://github.com/caura-ai/caura/commit/9daa1091960b312e75e6e1b2712f97f730d2a62a))
* **storage:** let filtered ANN lookups scan past other tenants (M-61) ([#1951](https://github.com/caura-ai/caura/issues/1951)) ([4a52760](https://github.com/caura-ai/caura/commit/4a5276082eca946320f1d8a33083258fe6ec583c))

## [3.25.1](https://github.com/caura-ai/caura/compare/backend-v3.25.0...backend-v3.25.1) (2026-10-06)


### Bug Fixes

* **ci:** compare boolean workflow inputs as booleans (M-03) ([#1947](https://github.com/caura-ai/caura/issues/1947)) ([fe8fbd7](https://github.com/caura-ai/caura/commit/fe8fbd744b8e73714b1bcf5f7aa9d420a15d1869))
* **forge:** rank a cluster's entities by mentions before the top-5 cut (M-45) ([#1949](https://github.com/caura-ai/caura/issues/1949)) ([1a4cb6c](https://github.com/caura-ai/caura/commit/1a4cb6c30f0d5ac6b5e395f9c872e9fca1c10830))
* **forge:** skip a cluster the model marked undistillable (M-44) ([#1948](https://github.com/caura-ai/caura/issues/1948)) ([194a204](https://github.com/caura-ai/caura/commit/194a204e22f88ae03cd234f0cf44d63ad14fce6c))
* **settings:** drop seven SECURITY_AUDIT_* settings nothing read (M-116) ([#1946](https://github.com/caura-ai/caura/issues/1946)) ([622c509](https://github.com/caura-ai/caura/commit/622c50916ac703f8eafd1c3b1517cbb07df0a533))


### Dependencies

* **docker:** bump datadog/serverless-init from `f494334` to `161423d` in /core-worker ([#1852](https://github.com/caura-ai/caura/issues/1852)) ([f441cd8](https://github.com/caura-ai/caura/commit/f441cd876a71bb1b627a9511c7fb79ceee345b0c))

## [3.25.0](https://github.com/caura-ai/caura/compare/backend-v3.24.1...backend-v3.25.0) (2026-10-06)


### Features

* **memories:** a signed-in person sees every memory scope ([#1943](https://github.com/caura-ai/caura/issues/1943)) ([5508199](https://github.com/caura-ai/caura/commit/5508199c73b654ea34bfaa6447fcbc1172c19633))
* **plugin:** label requests with the openclaw_plugin audit surface ([#1945](https://github.com/caura-ai/caura/issues/1945)) ([8230464](https://github.com/caura-ai/caura/commit/8230464dbd8e5a3af6d875be0433582df8eb724f))


### Bug Fixes

* **config:** bridge the embedding settings and document env-only knobs ([#1942](https://github.com/caura-ai/caura/issues/1942)) ([bab9cce](https://github.com/caura-ai/caura/commit/bab9cce4251360a21bc4756d1b9f221fff7b5bc8))

## [3.24.1](https://github.com/caura-ai/caura/compare/backend-v3.24.0...backend-v3.24.1) (2026-10-06)


### Bug Fixes

* **interview:** an LLM outage no longer consumes the window ([#1939](https://github.com/caura-ai/caura/issues/1939)) ([b896da5](https://github.com/caura-ai/caura/commit/b896da5cbb90d7462577caa334f49341962cff32))
* **startup:** refuse deferred mode on the in-process event bus ([#1941](https://github.com/caura-ai/caura/issues/1941)) ([406ebe4](https://github.com/caura-ai/caura/commit/406ebe4e718b750b48459d2e7eadec0039ac0ffa))


### Dependencies

* bump the uv-minor-patch group across 4 directories with 9 updates ([#1878](https://github.com/caura-ai/caura/issues/1878)) ([20a7dec](https://github.com/caura-ai/caura/commit/20a7deca6e78aacdc696acbbb27995496f379f6c))

## [3.24.0](https://github.com/caura-ai/caura/compare/backend-v3.23.1...backend-v3.24.0) (2026-10-06)


### Features

* **keystones:** version every keystone change, per tenant (g1.12) ([#1934](https://github.com/caura-ai/caura/issues/1934)) ([6297d8f](https://github.com/caura-ai/caura/commit/6297d8fa248d50960ef6494d6485eed6d02593b2))


### Bug Fixes

* **insights:** accept a related_memory_ids that is not a list ([#1936](https://github.com/caura-ai/caura/issues/1936)) ([de0b54f](https://github.com/caura-ai/caura/commit/de0b54f84c2c9ce2a34d273debeba8d554dcf777))
* **keystones:** refuse text Postgres can't read back, so one rule can't fail the list ([#1935](https://github.com/caura-ai/caura/issues/1935)) ([2439a76](https://github.com/caura-ai/caura/commit/2439a765ac15ac8a9d3c548fce472aecf3dfe9eb))
* **llm:** cache the Gemini provider per configuration, like OpenAI ([#1937](https://github.com/caura-ai/caura/issues/1937)) ([e09e08e](https://github.com/caura-ai/caura/commit/e09e08e929476795a19b15855b5ca453fd371b35))

## [3.23.1](https://github.com/caura-ai/caura/compare/backend-v3.23.0...backend-v3.23.1) (2026-10-06)


### Bug Fixes

* **audit:** filter the audit log by resource type and return its seq ([#1915](https://github.com/caura-ai/caura/issues/1915)) ([62ec868](https://github.com/caura-ai/caura/commit/62ec868a2bb276f98febed7e24686d7dabbf2790))
* **stats:** an agent's stats count its own private notes ([#1911](https://github.com/caura-ai/caura/issues/1911)) ([686df2a](https://github.com/caura-ai/caura/commit/686df2a9c2dd4e1403bb10062a720839b089381a))
* **stm:** refuse a bulletin write that names no fleet ([#1929](https://github.com/caura-ai/caura/issues/1929)) ([fb0664a](https://github.com/caura-ai/caura/commit/fb0664aa7b0435543903083f651174859bb005e9))

## [3.23.0](https://github.com/caura-ai/caura/compare/backend-v3.22.3...backend-v3.23.0) (2026-10-06)


### Features

* **audit:** record who made a governance write, and from which client ([#1884](https://github.com/caura-ai/caura/issues/1884)) ([5155a0a](https://github.com/caura-ai/caura/commit/5155a0a7194be899b379ce662f5fccbb57476251))
* **governance:** add the rule-set hash and its shared test vectors (g1.2) ([#1883](https://github.com/caura-ai/caura/issues/1883)) ([7d727b6](https://github.com/caura-ai/caura/commit/7d727b67c820a41736299ad23c657469beaaaa67))
* **keystones:** the list's envelope names its rules by their rule-set hash (g1.10) ([#1910](https://github.com/caura-ai/caura/issues/1910)) ([b1ac501](https://github.com/caura-ai/caura/commit/b1ac50139450119b2291abf424ae60ae179ec693))


### Bug Fixes

* **entities:** a proper-noun subject resolves in the write's own fleet ([#1881](https://github.com/caura-ai/caura/issues/1881)) ([d9913e6](https://github.com/caura-ai/caura/commit/d9913e674fdefa7d0074e3c94f21698f7d274d48))
* **fleet:** a malformed fleet_id is a 422, not a 500 ([#1895](https://github.com/caura-ai/caura/issues/1895)) ([b108a84](https://github.com/caura-ai/caura/commit/b108a84d70b4cf1ac0d60ee6fa4fac19f5a76981))
* thirteen reviewed OSS audit fixes, combined to merge in one CI run ([#1909](https://github.com/caura-ai/caura/issues/1909)) ([675baa5](https://github.com/caura-ai/caura/commit/675baa5596fce9d31d701b5683d9ce261c9883c8))


### Documentation

* **evidence:** establish canonical public claims registry ([#1887](https://github.com/caura-ai/caura/issues/1887)) ([401b907](https://github.com/caura-ai/caura/commit/401b907af693462e2ec4319cd278de5f5dd0b8d0))

## [3.22.3](https://github.com/caura-ai/caura/compare/backend-v3.22.2...backend-v3.22.3) (2026-10-06)


### Bug Fixes

* **conflicts:** dismissing a verdict reverts a loser it left unlinked ([#1885](https://github.com/caura-ai/caura/issues/1885)) ([967be3c](https://github.com/caura-ai/caura/commit/967be3c6fb4ad2cee30fc96dc39d4098f0c0ed21))
* **entities:** graph expansion skips edges with only deleted evidence ([#1879](https://github.com/caura-ai/caura/issues/1879)) ([aa2ec38](https://github.com/caura-ai/caura/commit/aa2ec387b960ade45788b7535d48be462ace8170))

## [3.22.2](https://github.com/caura-ai/caura/compare/backend-v3.22.1...backend-v3.22.2) (2026-10-06)


### Bug Fixes

* **entities:** the nightly merge keeps the first-seen name, evidence and keys ([#1876](https://github.com/caura-ai/caura/issues/1876)) ([a96e901](https://github.com/caura-ai/caura/commit/a96e90177bd889985d3d75041b249a70f8040c17))

## [3.22.1](https://github.com/caura-ai/caura/compare/backend-v3.22.0...backend-v3.22.1) (2026-10-06)


### Bug Fixes

* **sentinel:** scan what a skill ships and quarantine only what is dangerous ([#1864](https://github.com/caura-ai/caura/issues/1864)) ([0c6befc](https://github.com/caura-ai/caura/commit/0c6befceae2d57bdebd5f41a295a080dfde86bab))
* **skills-inbox:** a skill an agent staged can be rejected ([#1875](https://github.com/caura-ai/caura/issues/1875)) ([d14b41b](https://github.com/caura-ai/caura/commit/d14b41b6839f10cae4c9d5e5591bb45ed60a2fcb))

## [3.22.0](https://github.com/caura-ai/caura/compare/backend-v3.21.9...backend-v3.22.0) (2026-10-06)


### Features

* **audit:** filter the audit log by agent and memory, and page it with a keyset cursor ([#1842](https://github.com/caura-ai/caura/issues/1842)) ([2babd8d](https://github.com/caura-ai/caura/commit/2babd8d6d30e4c18be91dbf49f44b85e115ef82a))
* **compose:** run the lifecycle scheduler in the stock stack ([#1827](https://github.com/caura-ai/caura/issues/1827)) ([7de50d6](https://github.com/caura-ai/caura/commit/7de50d69c266c7dd36ec8a3eb426fcd19f96368b))
* **storage:** a backfill for rows whose parent is gone ([#1871](https://github.com/caura-ai/caura/issues/1871)) ([a1c13e1](https://github.com/caura-ai/caura/commit/a1c13e1f7618cf4f2d43a18382f4a572acbd9620))


### Bug Fixes

* **agent-digest:** run each org on the cadence it chose ([#1824](https://github.com/caura-ai/caura/issues/1824)) ([4aa1f59](https://github.com/caura-ai/caura/commit/4aa1f590b7e0c041329daeb37f7039c1a976f719))
* **auth:** hold install credentials to the agent they own on tune and docs ([#1859](https://github.com/caura-ai/caura/issues/1859)) ([601e300](https://github.com/caura-ai/caura/commit/601e300cb73e505d51243c89fbd5ed0edd439a56))
* **auth:** pair a scope_agent read with the caller's home tenant everywhere ([#1862](https://github.com/caura-ai/caura/issues/1862)) ([818cabe](https://github.com/caura-ai/caura/commit/818cabebfa75c062d4ce6bd733cb71dde308f978))
* **core-operations:** the reconcile tick survives a 2xx it cannot read ([#1826](https://github.com/caura-ai/caura/issues/1826)) ([4cc6419](https://github.com/caura-ai/caura/commit/4cc64199460ad539895a01b94967b2169576fa5b))
* **crystallizer:** reopen settled rows when a sweep setting changes, and settle an empty answer ([#1818](https://github.com/caura-ai/caura/issues/1818)) ([d485655](https://github.com/caura-ai/caura/commit/d485655d754a3a5cc0952617c7c772cd910c7bc6))
* **documents:** a fleet-bound reader sees tenant-wide skills on every read ([#1870](https://github.com/caura-ai/caura/issues/1870)) ([315c0cc](https://github.com/caura-ai/caura/commit/315c0cc40e4376056bc055612280ab80e7b489ce))
* **documents:** refuse agents awaiting approval and the interview collections ([#1865](https://github.com/caura-ai/caura/issues/1865)) ([348270d](https://github.com/caura-ai/caura/commit/348270d85ccf6a964143afdd724911de62119f47))
* **enrichment:** merge the inline write-back and fan out its own dates ([#1855](https://github.com/caura-ai/caura/issues/1855)) ([6974a67](https://github.com/caura-ai/caura/commit/6974a670323a12636b6a02a4ac085b76c57b6efc))
* **entities:** a relation re-upsert without a weight keeps the stored one ([#1831](https://github.com/caura-ai/caura/issues/1831)) ([4571ff1](https://github.com/caura-ai/caura/commit/4571ff1c3f7b4583616ca7379a74bc35c337a6e6))
* **entities:** an upsert merges into the stored entity and never removes from it ([#1830](https://github.com/caura-ai/caura/issues/1830)) ([cd75e0f](https://github.com/caura-ai/caura/commit/cd75e0f0fad8fc8976f93a18c0451b6a4e590964))
* **entities:** entity search finds aliases and takes the search text literally ([#1835](https://github.com/caura-ai/caura/issues/1835)) ([38e083d](https://github.com/caura-ai/caura/commit/38e083d7fa1be8068c92f55b70254873e54307b1))
* **entities:** entity-linking fleet scope, merge counts and backfill paging ([#1834](https://github.com/caura-ai/caura/issues/1834)) ([e613e26](https://github.com/caura-ai/caura/commit/e613e26eef981658b2195109b9a4b8e8a3688bb7))
* **entities:** extraction never writes a graph for text the memory no longer holds ([#1829](https://github.com/caura-ai/caura/issues/1829)) ([f867ed5](https://github.com/caura-ai/caura/commit/f867ed53d30f3efdf7ef66d5b91ef10949e09e3d))
* **entities:** graph writes take the memory write's fleet and trust gates ([#1874](https://github.com/caura-ai/caura/issues/1874)) ([e5524ec](https://github.com/caura-ai/caura/commit/e5524ece0bf732572f60f6eda6d5dbc118fc389d))
* **entities:** keep an entity hidden from an agent hidden by id and name ([#1866](https://github.com/caura-ai/caura/issues/1866)) ([a881fc4](https://github.com/caura-ai/caura/commit/a881fc46612e109ac8c150ae66715119c2d06fe3))
* **entities:** make exact lookups agree with the natural-key index ([#1828](https://github.com/caura-ai/caura/issues/1828)) ([cdc671f](https://github.com/caura-ai/caura/commit/cdc671f582d66853a384233a706c49185d0719a5))
* **entities:** nightly duplicate resolution merges within one fleet ([#1872](https://github.com/caura-ai/caura/issues/1872)) ([ad6df90](https://github.com/caura-ai/caura/commit/ad6df90a17ca4a2cbfb013e8c2cd68e112feebfa))
* **evolve:** name a rule skip whose supplied ids were all out of scope ([#1836](https://github.com/caura-ai/caura/issues/1836)) ([2248831](https://github.com/caura-ai/caura/commit/224883182430846ac4fbfe3c2ba7da25f64e298c))
* **ingest:** attribute the parent document and write facts in strong mode ([#1840](https://github.com/caura-ai/caura/issues/1840)) ([724454a](https://github.com/caura-ai/caura/commit/724454a04a48cfb0c216a3e1f572931e3b3c4656))
* **ingest:** block shared address space and untyped URL responses ([#1838](https://github.com/caura-ai/caura/issues/1838)) ([16ee566](https://github.com/caura-ai/caura/commit/16ee56609f85f232ecd1f1dfd91e0c0bac1b1fc5))
* **ingest:** build the parent summary from the governed facts ([#1857](https://github.com/caura-ai/caura/issues/1857)) ([43df44a](https://github.com/caura-ai/caura/commit/43df44a1d80b0cfa82a9fc41967fdf7d69b36943))
* **ingest:** keep code nested in list items and blockquotes ([#1837](https://github.com/caura-ai/caura/issues/1837)) ([b1f01f5](https://github.com/caura-ai/caura/commit/b1f01f57411db4a28eeb515067ef613d6e61a1c2))
* **ingest:** report failed sections and never cache a partial preview ([#1841](https://github.com/caura-ai/caura/issues/1841)) ([e9af600](https://github.com/caura-ai/caura/commit/e9af600545e39c8f5792ece65cd5bf0423846652))
* **ingest:** serve the doc-hash cache from the caller's own runs only ([#1839](https://github.com/caura-ai/caura/issues/1839)) ([80a733e](https://github.com/caura-ai/caura/commit/80a733e68260e179fcdebcb988486de56d6bc747))
* **lifecycle:** honour the per-tenant lifecycle automation switch in the nightly fanout ([#1823](https://github.com/caura-ai/caura/issues/1823)) ([14848fc](https://github.com/caura-ai/caura/commit/14848fcf8bbc6e68742c2b427b7b2ebeff4625ae))
* **lifecycle:** never run an op unclaimed, and retry its success write in place ([#1821](https://github.com/caura-ai/caura/issues/1821)) ([071a8a2](https://github.com/caura-ai/caura/commit/071a8a26ecb8df73b1d11c8a7f5e75fb07edbd37))
* **memories:** a content edit clears the old predicate and object with the subject ([#1832](https://github.com/caura-ai/caura/issues/1832)) ([90e14b5](https://github.com/caura-ai/caura/commit/90e14b5a231ae075d21520035cb096faee303d51))
* **memories:** a parent PATCH reaches the rows derived from it ([#1860](https://github.com/caura-ai/caura/issues/1860)) ([2db09c6](https://github.com/caura-ai/caura/commit/2db09c68a57d1a1f2f4f3a1d62df43604fd9bb7d))
* **memories:** an auto-chunked write keeps its links, inferred flag and types ([#1869](https://github.com/caura-ai/caura/issues/1869)) ([f01083b](https://github.com/caura-ai/caura/commit/f01083b1b38eb4808ef9ea57fc962eff6530829d))
* **memory:** re-enrich and govern an edited memory's new text ([#1858](https://github.com/caura-ai/caura/issues/1858)) ([0538c8a](https://github.com/caura-ai/caura/commit/0538c8adff05debe70fdb31da0d4673921d3fab0))
* **pipeline:** create an identifier subject's entity only after the row is written ([#1833](https://github.com/caura-ai/caura/issues/1833)) ([268a740](https://github.com/caura-ai/caura/commit/268a7408298a45de934e76e0eaf56fd3646c09e7))
* **plugin:** the memory-flush turn honors the auto-write opt-out ([#1868](https://github.com/caura-ai/caura/issues/1868)) ([ea13ec8](https://github.com/caura-ai/caura/commit/ea13ec8570952375824d09493101587f5e13f1c4))
* **storage:** add create-only agent registration for provisioning ([#1867](https://github.com/caura-ai/caura/issues/1867)) ([0b19738](https://github.com/caura-ai/caura/commit/0b197388fc779fceb7fed1dc22779003abd6071e))
* **storage:** address a document by its exact collection and doc_id ([#1861](https://github.com/caura-ai/caura/issues/1861)) ([951249f](https://github.com/caura-ai/caura/commit/951249fbc8e890905590212f4c0d95ffb5cc338e))
* **storage:** an entity named only as a memory's subject follows its visibility ([#1863](https://github.com/caura-ai/caura/issues/1863)) ([daf69f9](https://github.com/caura-ai/caura/commit/daf69f9f01c19567d1dd9f34a8a4dee17f86670e))
* **storage:** index the ingest doc-hash lookup ([#1856](https://github.com/caura-ai/caura/issues/1856)) ([63c83e9](https://github.com/caura-ai/caura/commit/63c83e904d463dc073b6c547b32df0e87cf316ca))

## [3.21.9](https://github.com/caura-ai/caura/compare/backend-v3.21.8...backend-v3.21.9) (2026-10-04)


### Bug Fixes

* **conflicts:** dismissing a conflict undoes detection's change to the pair ([#1814](https://github.com/caura-ai/caura/issues/1814)) ([78fc742](https://github.com/caura-ai/caura/commit/78fc7426176bc4562baf710e477e22f74c08d98c))
* **crystallizer:** hold agent credentials to their fleet below trust 3 ([#1817](https://github.com/caura-ai/caura/issues/1817)) ([cc37c9e](https://github.com/caura-ai/caura/commit/cc37c9e381e780709242b2f3f08f629fae340c75))
* **crystallizer:** name the near-duplicates and their threshold in the report, and read each shared input once per run ([#1819](https://github.com/caura-ai/caura/issues/1819)) ([0820f7d](https://github.com/caura-ai/caura/commit/0820f7dcc52281a51311a01bfc554a219675da07))
* **storage:** page the dedup sweep in a total order and scope the tenant-wide sweep gate ([#1816](https://github.com/caura-ai/caura/issues/1816)) ([fcf5102](https://github.com/caura-ai/caura/commit/fcf51029cef6c070eb3eaccaef270b0a48b13d54))

## [3.21.8](https://github.com/caura-ai/caura/compare/backend-v3.21.7...backend-v3.21.8) (2026-10-04)


### Bug Fixes

* **contradiction:** keep Path C's judge fallback and leave RDF verdicts to the RDF pass ([#1812](https://github.com/caura-ai/caura/issues/1812)) ([2b3770c](https://github.com/caura-ai/caura/commit/2b3770c7817b0831f90198d28b27e67fd9880856))
* **contradiction:** record every loser no chain edge points at ([#1815](https://github.com/caura-ai/caura/issues/1815)) ([e7b779a](https://github.com/caura-ai/caura/commit/e7b779acba5be2f6a77276bd36d2986c496f5e49))
* **plugin:** accept no server-pushed code or instructions over plain HTTP ([#1808](https://github.com/caura-ai/caura/issues/1808)) ([6c4bc6b](https://github.com/caura-ai/caura/commit/6c4bc6b9addaf06b9cd61a1b7fc5a41b722e0a58))


### Dependencies

* **actions:** bump the actions group across 1 directory with 2 updates ([#1754](https://github.com/caura-ai/caura/issues/1754)) ([d66b27d](https://github.com/caura-ai/caura/commit/d66b27df6e1bcaf1e72e35d6cf3c9925ec16547d))
* update google-cloud-aiplatform requirement from &lt;3,&gt;=2.1.3 to &gt;=2.2.0,&lt;3 ([#1753](https://github.com/caura-ai/caura/issues/1753)) ([360ee02](https://github.com/caura-ai/caura/commit/360ee021ce9c75dd068452b709b82f268c381cb9))


### Documentation

* **api:** say superseded_by is the older memory this one replaced ([#1813](https://github.com/caura-ai/caura/issues/1813)) ([ae56d23](https://github.com/caura-ai/caura/commit/ae56d23658830b2698d2f606852c3914fd130328))

## [3.21.7](https://github.com/caura-ai/caura/compare/backend-v3.21.6...backend-v3.21.7) (2026-10-04)


### Dependencies

* **clients:** bump the clients-npm-minor-patch group across 1 directory with 2 updates ([#1755](https://github.com/caura-ai/caura/issues/1755)) ([07ade6a](https://github.com/caura-ai/caura/commit/07ade6aa288524a82c52bba5c7fbae8da9ae38f7))

## [3.21.6](https://github.com/caura-ai/caura/compare/backend-v3.21.5...backend-v3.21.6) (2026-10-04)


### Bug Fixes

* **clients:** refuse to send the API key over plain HTTP to another host ([#1807](https://github.com/caura-ai/caura/issues/1807)) ([41a4acc](https://github.com/caura-ai/caura/commit/41a4acc676d99296c368fbe507fb2d7305aaa3e0))
* **core-api:** rate-limit by what auth verified, never a raw key header ([#1803](https://github.com/caura-ai/caura/issues/1803)) ([25cab70](https://github.com/caura-ai/caura/commit/25cab700f7973210641a05c9cdda2669a28fc5db))

## [3.21.5](https://github.com/caura-ai/caura/compare/backend-v3.21.4...backend-v3.21.5) (2026-10-04)


### Bug Fixes

* **core-api:** refuse org members on settings and agent trust, fleet and delete ([#1805](https://github.com/caura-ai/caura/issues/1805)) ([abf91f9](https://github.com/caura-ai/caura/commit/abf91f90232c7bec4f80a55b5a90de1e6b5457e4))
* **storage:** make the pg_locks debug route opt-in and scope it to storage's sessions ([#1804](https://github.com/caura-ai/caura/issues/1804)) ([9dee7d6](https://github.com/caura-ai/caura/commit/9dee7d67c26727b416b12d9d0c19bda294799346))
* **telemetry:** preview reads the deployment identity without creating it ([#1801](https://github.com/caura-ai/caura/issues/1801)) ([05d44d5](https://github.com/caura-ai/caura/commit/05d44d522925bbd00440940ae80a2c3dd1e70bf6))

## [3.21.4](https://github.com/caura-ai/caura/compare/backend-v3.21.3...backend-v3.21.4) (2026-10-03)


### Bug Fixes

* **core-api:** guard hosted sandboxes and test routes like production ([#1800](https://github.com/caura-ai/caura/issues/1800)) ([b5b27ab](https://github.com/caura-ai/caura/commit/b5b27ab5426c9ab19c54a1b9dbcd6c8b6bab67cf))

## [3.21.3](https://github.com/caura-ai/caura/compare/backend-v3.21.2...backend-v3.21.3) (2026-10-03)


### Bug Fixes

* **settings:** encrypt provider keys stored before api_keys encryption ([#1798](https://github.com/caura-ai/caura/issues/1798)) ([6cd6ec6](https://github.com/caura-ai/caura/commit/6cd6ec69ab3f3eaba0174d228abf5b23771c5336))
* **settings:** mask provider keys in historical settings audit rows ([#1797](https://github.com/caura-ai/caura/issues/1797)) ([fcb8b87](https://github.com/caura-ai/caura/commit/fcb8b87d0e04b82ecf9b3b7dae7958403ac04618))

## [3.21.2](https://github.com/caura-ai/caura/compare/backend-v3.21.1...backend-v3.21.2) (2026-10-03)


### Bug Fixes

* **graph:** hide graph data mined from soft-deleted memories from every reader ([#1796](https://github.com/caura-ai/caura/issues/1796)) ([97315d0](https://github.com/caura-ai/caura/commit/97315d06979beab324b8e400be911e46b722c2b1))
* **interview:** admit a fleet node's window only on the request sent to it ([#1792](https://github.com/caura-ai/caura/issues/1792)) ([4c56b8e](https://github.com/caura-ai/caura/commit/4c56b8ed1af4d2d4972c79c048b535da0e95630e))
* **models:** declare the JSON columns migration 001 creates as json ([#1794](https://github.com/caura-ai/caura/issues/1794)) ([e0a0a9b](https://github.com/caura-ai/caura/commit/e0a0a9bb6359b1395ca31b03a13b59d0df302258))

## [3.21.1](https://github.com/caura-ai/caura/compare/backend-v3.21.0...backend-v3.21.1) (2026-10-03)


### Bug Fixes

* **fleet:** bind each node to the credential that heartbeats it ([#1789](https://github.com/caura-ai/caura/issues/1789)) ([078b2c1](https://github.com/caura-ai/caura/commit/078b2c16a1bc8336d1176d18404824bbd3eefa08))

## [3.21.0](https://github.com/caura-ai/caura/compare/backend-v3.20.1...backend-v3.21.0) (2026-10-03)


### Features

* **contradiction:** add a per-tenant switch to turn contradiction detection off (SIDE-58) ([#1761](https://github.com/caura-ai/caura/issues/1761)) ([8ce0fff](https://github.com/caura-ai/caura/commit/8ce0fffbfbcedd20ee6f8b34c5a20bb615111b75))
* **search:** per-request recall_boost/entity_boost opt-outs on REST /search ([#1763](https://github.com/caura-ai/caura/issues/1763)) ([9a6eb4e](https://github.com/caura-ai/caura/commit/9a6eb4eda90d537c42fcc3de7c14ce2543425c2b))
* **stats:** report pending background work and a settled flag on GET /memories/stats ([#1768](https://github.com/caura-ai/caura/issues/1768)) ([5ea8f80](https://github.com/caura-ai/caura/commit/5ea8f8024ba4b49f711898b8f182681a4da670a6))


### Bug Fixes

* apply the same identity, trust, fleet and visibility rules across write paths, lifecycle and audit ([#1775](https://github.com/caura-ai/caura/issues/1775)) ([b58759f](https://github.com/caura-ai/caura/commit/b58759f0da0b2a6921a070723c25f6c353a5a7bf))
* **audit:** give the audit flusher's storage-slot acquire its own budget (oss-0927-m-04) ([#1741](https://github.com/caura-ai/caura/issues/1741)) ([ac33b26](https://github.com/caura-ai/caura/commit/ac33b26f080846517a3d900e4012eacb7a07ad89))
* **ci:** isolate review tools from runner credentials ([#1784](https://github.com/caura-ai/caura/issues/1784)) ([5bc489e](https://github.com/caura-ai/caura/commit/5bc489ec4d833045253eefa81a013d15759220cf))
* **ci:** validate review-memory authors before model capture ([#1783](https://github.com/caura-ai/caura/issues/1783)) ([2273911](https://github.com/caura-ai/caura/commit/2273911588f495ef6a8cf07bb88a212efd2ccefc))
* **embed:** record the re-embed give-up that reported success (oss-0924-m-05) ([#1733](https://github.com/caura-ai/caura/issues/1733)) ([d9ee8a5](https://github.com/caura-ai/caura/commit/d9ee8a5572b6125a04de1a4a088b1dd5cb5ef540))
* **enrich:** record the enrichment give-up that reported success (oss-0927-m-02) ([#1736](https://github.com/caura-ai/caura/issues/1736)) ([94a142b](https://github.com/caura-ai/caura/commit/94a142b3a808ae024b0382d98f609e515f05ad0a))
* **events:** refuse a forge dry_run instead of silently running for real ([#1737](https://github.com/caura-ai/caura/issues/1737)) ([2e10e33](https://github.com/caura-ai/caura/commit/2e10e33eac9d496f2f7ea3ba3c2c486262fd2c43))
* **graph:** preserve relations with surviving evidence ([#1787](https://github.com/caura-ai/caura/issues/1787)) ([37f8f15](https://github.com/caura-ai/caura/commit/37f8f15877121037eba98d9cbba6934208a17e18))
* **graph:** validate relation errors and tenant-scope overlap seeds ([#1782](https://github.com/caura-ai/caura/issues/1782)) ([17da42f](https://github.com/caura-ai/caura/commit/17da42f54b91249dd4ffcb0e16d3e91f499d5fe6))
* **interview:** accept adapter streams and bind them to their agent ([#1788](https://github.com/caura-ai/caura/issues/1788)) ([3930964](https://github.com/caura-ai/caura/commit/39309640336da2d2c466286e7693598fbeb6bf62))
* lifecycle dedup cadence, bulk write ordering, fresh reads, skill fleet scope, PII policy on edits ([#1772](https://github.com/caura-ai/caura/issues/1772)) ([f5983a0](https://github.com/caura-ai/caura/commit/f5983a0081bb977d171d50854cc6b075520002b6))
* lifecycle, storage, write-path and configuration reliability ([#1776](https://github.com/caura-ai/caura/issues/1776)) ([adca395](https://github.com/caura-ai/caura/commit/adca3951dc575f496f76d54b39c83b7d749dc843))
* **lifecycle:** settle the embed-backfill topic on one spelling ([#1739](https://github.com/caura-ai/caura/issues/1739)) ([586b249](https://github.com/caura-ai/caura/commit/586b249518c3f5db173a70cd3b8d1f2d5ccb3b11))
* **llm:** refuse anthropic structured output instead of silently faking it (oss-0915-m-01) ([#1742](https://github.com/caura-ai/caura/issues/1742)) ([fab8174](https://github.com/caura-ai/caura/commit/fab81744a3a43a753696523edfe26954892b0e18))
* low-batch (oss-0909-l-02, l-03, l-04) ([#1744](https://github.com/caura-ai/caura/issues/1744)) ([77abe9e](https://github.com/caura-ai/caura/commit/77abe9e86524a6fd0d1c117f9818c77199e65355))
* **plugin:** align tool parameters and document requests with REST ([#1779](https://github.com/caura-ai/caura/issues/1779)) ([b3ef98d](https://github.com/caura-ai/caura/commit/b3ef98d40ab931c7bbf5c3b89cab7b3aafedffd6))
* **plugin:** bound credential provisioning and reject API redirects ([#1780](https://github.com/caura-ai/caura/issues/1780)) ([8bf503d](https://github.com/caura-ai/caura/commit/8bf503d13031ea48c2027d228b5f12a66f028c97))
* **plugin:** honor auto-write opt-out for conversation persistence ([#1778](https://github.com/caura-ai/caura/issues/1778)) ([ad8f8c3](https://github.com/caura-ai/caura/commit/ad8f8c3501325a8a908a56fdab800d6a5334c60b))
* **plugin:** preserve keystone truncation and normalize tool results ([#1781](https://github.com/caura-ai/caura/issues/1781)) ([1adae88](https://github.com/caura-ai/caura/commit/1adae8887701723b81e3d570d4ed9eb319aa7a34))
* **plugin:** refuse to send the API key over plain HTTP to non-loopback hosts (oss-0917-m-01) ([#1745](https://github.com/caura-ai/caura/issues/1745)) ([4981f45](https://github.com/caura-ai/caura/commit/4981f45cab1029d1f33009c0529302b9309a093b))
* **ratchet:** a new file inherits old-name lines only from files the change deletes ([#1785](https://github.com/caura-ai/caura/issues/1785)) ([71b8883](https://github.com/caura-ai/caura/commit/71b88832514bce31cb24570521b355c9ab85e31c))
* **ratchet:** read a JSON key's $comment marker on the line below it ([#1732](https://github.com/caura-ai/caura/issues/1732)) ([a196921](https://github.com/caura-ai/caura/commit/a196921031872f4a221e2d0e2023133bd5d69836))
* respect memory visibility in lifecycle passes, keep distinct entities apart, bound Google LLM calls ([#1771](https://github.com/caura-ai/caura/issues/1771)) ([bed4935](https://github.com/caura-ai/caura/commit/bed49357c1c11eb698c994f683773d8c8996e9a2))
* **search:** caller-named top_k beats profile/tenant default top_k ([#1764](https://github.com/caura-ai/caura/issues/1764)) ([47c2796](https://github.com/caura-ai/caura/commit/47c2796734e99e12e71f926536f41478e64d143b))
* **search:** honour explicit top_k on recent_context; expose retrieval strategy header ([#1762](https://github.com/caura-ai/caura/issues/1762)) ([b6dde15](https://github.com/caura-ai/caura/commit/b6dde154d2504f72c941f1890af1cacae83bebbc))
* **settings:** let a null unset a search.default_profile knob ([#1765](https://github.com/caura-ai/caura/issues/1765)) ([0e6f4ab](https://github.com/caura-ai/caura/commit/0e6f4ab8729dae021d21edd7de43f19bfe47a968))
* **storage:** compile the stats breakdown filter without psycopg bind casts ([#1790](https://github.com/caura-ai/caura/issues/1790)) ([11d5d13](https://github.com/caura-ai/caura/commit/11d5d13168370628da8b303225b93a6ba94787f5))
* **tasks:** record the three known-open give-ups; exclude the audit one (oss-0927-m-03) ([#1746](https://github.com/caura-ai/caura/issues/1746)) ([2f6c247](https://github.com/caura-ai/caura/commit/2f6c247a2388ec850176fa1e30c90cf546d45108))
* **tests:** let unit-marked tests run without a database ([#1747](https://github.com/caura-ai/caura/issues/1747)) ([51542cb](https://github.com/caura-ai/caura/commit/51542cb92a882fe9027ae67fe6773e037d8cdfba))
* tighten fleet command validation, installer URL handling and settings storage ([#1769](https://github.com/caura-ai/caura/issues/1769)) ([f96768c](https://github.com/caura-ai/caura/commit/f96768c7fe1fd46c903c130946b841ba5fe07a33))


### Dependencies

* bump the uv-minor-patch group across 4 directories with 9 updates ([#1770](https://github.com/caura-ai/caura/issues/1770)) ([0194ce6](https://github.com/caura-ai/caura/commit/0194ce69c6b7afdb457e06220bd2e8140423fe99))
* update sqlalchemy[asyncio] requirement from &lt;2.1,&gt;=2.0.51 to &gt;=2.0.51,&lt;2.2 in /core-storage-api ([#1758](https://github.com/caura-ai/caura/issues/1758)) ([1e9d73f](https://github.com/caura-ai/caura/commit/1e9d73f5117ae1236205c6d5c44ff41c9766fb64))


### Documentation

* **embedding:** stop telling operators the nightly sweep repairs unembedded rows (oss-0927-h-01) ([#1740](https://github.com/caura-ai/caura/issues/1740)) ([b6cc308](https://github.com/caura-ai/caura/commit/b6cc30876378916a5faf6d61f93373afb489ad06))
* **embedding:** the gateway's None is not queued for a backfill sweep (oss-0927-m-01) ([#1735](https://github.com/caura-ai/caura/issues/1735)) ([5e1179e](https://github.com/caura-ai/caura/commit/5e1179eed273b9c276bebbb11612c9aef7bb8c0a))
* update Eldad's GitHub handle to [@eldad-caura-ai](https://github.com/eldad-caura-ai) ([#1767](https://github.com/caura-ai/caura/issues/1767)) ([d148bb6](https://github.com/caura-ai/caura/commit/d148bb6922b26a3945aaec6554413be1de95de70))

## [3.20.1](https://github.com/caura-ai/caura/compare/backend-v3.20.0...backend-v3.20.1) (2026-09-27)


### Bug Fixes

* **keystones:** derive the verified trust floor from identity provenance (oss-0922-m-03) ([#1723](https://github.com/caura-ai/caura/issues/1723)) ([6126c85](https://github.com/caura-ai/caura/commit/6126c8503ed4622879ae6f7c0fec66964fa0a751))
* **mcp:** give tools/call the request budget its bulkhead already claims (oss-0924-h-02) ([#1726](https://github.com/caura-ai/caura/issues/1726)) ([e781140](https://github.com/caura-ai/caura/commit/e78114088597b78508c20f08070ed71f7b73f1ce))
* **search:** forward strict_fleet_scoping from the classifier's entity FTS ([#1728](https://github.com/caura-ai/caura/issues/1728)) ([fe30557](https://github.com/caura-ai/caura/commit/fe30557e80cce62f1c90c446b55513a799790b14))
* **settings:** drop skills_factory.forge.llm_tokens_per_run, a knob nothing read ([#1729](https://github.com/caura-ai/caura/issues/1729)) ([43ebec3](https://github.com/caura-ai/caura/commit/43ebec3f851193c6377d501a0dc845347cca3125))


### Documentation

* **guards:** the un-embedded reservation is not a backfill window ([#1731](https://github.com/caura-ai/caura/issues/1731)) ([2998c07](https://github.com/caura-ai/caura/commit/2998c07498a795074699b38433ea2e0631298b45))
* **m-05:** split the 2,139 un-embedded rows by provenance before anyone sizes them ([#1725](https://github.com/caura-ai/caura/issues/1725)) ([6b5930c](https://github.com/caura-ai/caura/commit/6b5930c03cce966f2e05a85a305b2d0d845d231c))

## [3.20.0](https://github.com/caura-ai/caura/compare/backend-v3.19.2...backend-v3.20.0) (2026-09-26)


### Features

* **llm:** add Atlas Cloud provider ([#1510](https://github.com/caura-ai/caura/issues/1510)) ([0ee34f4](https://github.com/caura-ai/caura/commit/0ee34f4cbf8d590ca8f8b209493e950c6402817c))


### Bug Fixes

* **api:** align ConflictOut OpenAPI response with runtime schema fields ([#1536](https://github.com/caura-ai/caura/issues/1536)) ([1f929dc](https://github.com/caura-ai/caura/commit/1f929dcef4d8d909600b1d336088172ccc42d1db))
* **client-python:** ship the Apache-2.0 LICENSE in the published package ([#1031](https://github.com/caura-ai/caura/issues/1031)) ([820d60b](https://github.com/caura-ai/caura/commit/820d60b315ec89c623f315392046a88e3852dd82))
* **client-ts:** ship the Apache-2.0 LICENSE in the npm package ([#1032](https://github.com/caura-ai/caura/issues/1032)) ([26231d4](https://github.com/caura-ai/caura/commit/26231d4c477d826161b8b3acc3868ea22a3adaa7))
* **contradiction:** give the forward chain-edge writes the CAS their comments claimed ([#1727](https://github.com/caura-ai/caura/issues/1727)) ([4599871](https://github.com/caura-ai/caura/commit/45998718d1dce12b8b27925080857a926cdbada1))
* **plugin:** stop re-requesting agent keys after the provision route 404s ([#1718](https://github.com/caura-ai/caura/issues/1718)) ([b5fe391](https://github.com/caura-ai/caura/commit/b5fe3911047379cd812373a4e7e47a41e6d8f909))
* **worker:** stop warning that the async path does not fan out — it has since A70 (oss-0924-m-03) ([#1724](https://github.com/caura-ai/caura/issues/1724)) ([cb84511](https://github.com/caura-ai/caura/commit/cb84511e8ffbe42bfb6e37fa2915a907bf6a3822))

## [3.19.2](https://github.com/caura-ai/caura/compare/backend-v3.19.1...backend-v3.19.2) (2026-09-25)


### Dependencies

* cap SQLAlchemy below 2.1, whose typing change broke CI ([#1719](https://github.com/caura-ai/caura/issues/1719)) ([429824f](https://github.com/caura-ai/caura/commit/429824f604caadb318444fa9195f2f56502a968b))

## [3.19.1](https://github.com/caura-ai/caura/compare/backend-v3.19.0...backend-v3.19.1) (2026-09-24)


### Bug Fixes

* **observability:** carry timeout attribution to the opt-out routes and MCP ([#1715](https://github.com/caura-ai/caura/issues/1715)) ([ebe8881](https://github.com/caura-ai/caura/commit/ebe8881cd9fb719cbefc2db249fd726bf6b38763))


### Documentation

* **c-03:** qualify the +2.4pp claim, which shipped unqualified on a public repo ([#1716](https://github.com/caura-ai/caura/issues/1716)) ([97fa519](https://github.com/caura-ai/caura/commit/97fa51918079df9be3f009646d095888c9be6963))
* **search:** the pm-0918-c-01 search-path bisect (09/18 c-01) ([#1712](https://github.com/caura-ai/caura/issues/1712)) ([a4b4314](https://github.com/caura-ai/caura/commit/a4b431403f17926f6a04f45f579f3a9c23a5cce0))

## [3.19.0](https://github.com/caura-ai/caura/compare/backend-v3.18.1...backend-v3.19.0) (2026-09-24)


### Features

* **search:** let a caller or a tenant exclude fan-out children (09/18 c-03) ([#1708](https://github.com/caura-ai/caura/issues/1708)) ([1c98ce1](https://github.com/caura-ai/caura/commit/1c98ce188ce2bf2e5835e16906f0fdbc077456b3))


### Bug Fixes

* **api:** make the 504 name the layer that ate the request budget (ax-0917-h-01/h-02) ([#1707](https://github.com/caura-ai/caura/issues/1707)) ([68d49fa](https://github.com/caura-ai/caura/commit/68d49fa9ce9d1a008c99806c032f745c92dce85b))
* **installer:** verify TLS unless asked to trust on first use ([#1711](https://github.com/caura-ai/caura/issues/1711)) ([cab9eed](https://github.com/caura-ai/caura/commit/cab9eed7334863dd3e6f0c3fa2285de2eb5209b1))


### Documentation

* **c-01:** measure what a deferred title does to FTS rank and ordering ([#1704](https://github.com/caura-ai/caura/issues/1704)) ([2e7937a](https://github.com/caura-ai/caura/commit/2e7937a9e28808acaeacba6a9b901edafd7ec54e))
* **comments:** give the a57 findings doc a findable path ([#1709](https://github.com/caura-ai/caura/issues/1709)) ([ea4d066](https://github.com/caura-ai/caura/commit/ea4d06687064d28b948f286d65e217158861e582))
* **search:** measure the include_derived blast radius (09/18 c-03) ([#1703](https://github.com/caura-ai/caura/issues/1703)) ([ee482a9](https://github.com/caura-ai/caura/commit/ee482a9f6bc4172dd298c430450dd17d48b91986))

## [3.18.1](https://github.com/caura-ai/caura/compare/backend-v3.18.0...backend-v3.18.1) (2026-09-23)


### Bug Fixes

* **contradiction:** stop Path C orphaning a conflicted row (09/22 L-12) ([#1690](https://github.com/caura-ai/caura/issues/1690)) ([469f597](https://github.com/caura-ai/caura/commit/469f597371cbf330b11c7d759f917bae380890c3))
* **documents:** answer a memories-shaped write body with the document shape (09/17 m-13) ([#1688](https://github.com/caura-ai/caura/issues/1688)) ([9f3aecc](https://github.com/caura-ai/caura/commit/9f3aecc733128fc0989814d71348dea953ad5dda))
* **forge:** stop skipped clusters from spending the run's write budget ([#1687](https://github.com/caura-ai/caura/issues/1687)) ([5132e20](https://github.com/caura-ai/caura/commit/5132e20e3bc2a568e152537c62acf39c2fd304bf))
* **memory:** make caller ownership of summary/tags durable on the row (09/02 L-08) ([#1693](https://github.com/caura-ai/caura/issues/1693)) ([6cce76a](https://github.com/caura-ai/caura/commit/6cce76aad6fc7df4d0c89a1e9e4b0aa85c87e845))
* **sentinel:** scan name + tags, and settle the support_files checks (09/02 L-01, L-02) ([#1689](https://github.com/caura-ai/caura/issues/1689)) ([7527a71](https://github.com/caura-ai/caura/commit/7527a7121141ae2cf0c227bd9d0e821176f423ca))
* **storage:** say when an unapplied migration is the expected outcome ([#1700](https://github.com/caura-ai/caura/issues/1700)) ([d83a0a3](https://github.com/caura-ai/caura/commit/d83a0a37636a20ccf42d4e6fd476a2773e58e50a))


### Dependencies

* bump the uv-majors group across 2 directories with 1 update ([#1590](https://github.com/caura-ai/caura/issues/1590)) ([5c86e9d](https://github.com/caura-ai/caura/commit/5c86e9d7a046cc1f8cf331e0dbfcbe46180b2916))

## [3.18.0](https://github.com/caura-ai/caura/compare/backend-v3.17.2...backend-v3.18.0) (2026-09-23)


### Features

* add dual-read service agent identities (step 1) ([#1676](https://github.com/caura-ai/caura/issues/1676)) ([1d8d55e](https://github.com/caura-ai/caura/commit/1d8d55e8a65e56e3538a1be3442a42d839263135))
* **api:** resolve tenant_id from the credential when a body omits it ([#1634](https://github.com/caura-ai/caura/issues/1634)) ([f496b27](https://github.com/caura-ai/caura/commit/f496b2723b41a0be4c44f8a8a22c95bbb0a76d51))
* **clients:** hold the memclaw-client name as a truthful redirect shell (0.5.1) ([#1646](https://github.com/caura-ai/caura/issues/1646)) ([5e2a3a9](https://github.com/caura-ai/caura/commit/5e2a3a90fbde6a779539ef4d7bb389b8baee080b))
* **contradiction:** treat provenance and containment as single-valued ([#1678](https://github.com/caura-ai/caura/issues/1678)) ([352f616](https://github.com/caura-ai/caura/commit/352f616516624680b952a69d402550c8052695b4))
* **documents:** record which agent wrote a document ([#1652](https://github.com/caura-ai/caura/issues/1652)) ([1989376](https://github.com/caura-ai/caura/commit/19893762ace6e5aecf7692697553f4b00f34a01e))
* **enrichment:** make the atomic-fact fan-out switchable per tenant ([#1677](https://github.com/caura-ai/caura/issues/1677)) ([4ab590f](https://github.com/caura-ai/caura/commit/4ab590f933cd668de2d2f65a3cda2158cc042ff4))
* **mcp:** bill the batch write, and count the verdicts nobody could determine ([#1675](https://github.com/caura-ai/caura/issues/1675)) ([0f3fd2b](https://github.com/caura-ai/caura/commit/0f3fd2b79ab056030be1f3b40032510bc6609183))


### Bug Fixes

* **agents:** confirm a lookup miss against the primary before creating ([#1647](https://github.com/caura-ai/caura/issues/1647)) ([88e8a1b](https://github.com/caura-ai/caura/commit/88e8a1b33f58c48121cc26a78d71964a64644719))
* **agents:** read the agent back from the primary after writing it ([#1641](https://github.com/caura-ai/caura/issues/1641)) ([2334d19](https://github.com/caura-ai/caura/commit/2334d1916f63b6269e337cc00972398001bd94bb))
* **api:** give an unmatched route the error envelope, and name the real ones ([#1636](https://github.com/caura-ai/caura/issues/1636)) ([c297e0e](https://github.com/caura-ai/caura/commit/c297e0edab82611dd654dbdf3d161be1496c9dad))
* **api:** let an agent credential's own identity fill an omitted agent_id (ax-0917-m-16) ([#1696](https://github.com/caura-ai/caura/issues/1696)) ([9311e43](https://github.com/caura-ai/caura/commit/9311e43adc6624b882cd8a260ba4fbd90a3a75d2))
* **api:** make the request-budget 504 readable instead of `{"detail":...}` ([#1633](https://github.com/caura-ai/caura/issues/1633)) ([fe096f7](https://github.com/caura-ai/caura/commit/fe096f7955bcae2db0b19358f4f0b069260ff7d4))
* **api:** retire legacy service agent ids (step 3) ([#1694](https://github.com/caura-ai/caura/issues/1694)) ([c944bec](https://github.com/caura-ai/caura/commit/c944bece013ffd5f6aeaf0b0bd72ce549c32d491))
* **api:** stop the plan quota from squatting on X-RateLimit-* ([#1679](https://github.com/caura-ai/caura/issues/1679)) ([6242aba](https://github.com/caura-ai/caura/commit/6242aba0c4fbddaeba6904685434b86c4c491c31))
* **c-04:** make the worker-path test able to fail, and close the review's remainder ([#1682](https://github.com/caura-ai/caura/issues/1682)) ([4c0b3bb](https://github.com/caura-ai/caura/commit/4c0b3bbb65c5fabdda846d4b997bfffcbe95befc))
* **extraction:** stop two surface forms clobbering each other's aliases (09/02 L-32) ([#1681](https://github.com/caura-ai/caura/issues/1681)) ([9e57349](https://github.com/caura-ai/caura/commit/9e57349c967ec62e9eed611de860432e2d8f4e4a))
* **idempotency:** record the key even when the caller disconnects (ax-0917-h-09) ([#1629](https://github.com/caura-ai/caura/issues/1629)) ([33e9692](https://github.com/caura-ai/caura/commit/33e9692427045e70fbed4ffa62748e9af383a419))
* **memories:** make the expiry sweep cover expires_at (09/02 M-60) ([#1692](https://github.com/caura-ai/caura/issues/1692)) ([6230230](https://github.com/caura-ai/caura/commit/62302301d618c81a9a488d13aeb9e6f589ef4b8b))
* **sentinel:** point the memory-id stuffing check at the field Forge writes (09/02 L-35) ([#1541](https://github.com/caura-ai/caura/issues/1541)) ([3a5fccd](https://github.com/caura-ai/caura/commit/3a5fccdf6fd815f85e70b67b2fe8bcd9a8ff9a3d))
* **storage:** migrate legacy service agent ids (step 2) ([#1683](https://github.com/caura-ai/caura/issues/1683)) ([f664d86](https://github.com/caura-ai/caura/commit/f664d86f73479f649441180bb79d7b43871c3f4b))
* **storage:** report schema drift at startup ([#1655](https://github.com/caura-ai/caura/issues/1655)) ([8bf3012](https://github.com/caura-ai/caura/commit/8bf301241008b1b34d273e162996c72b90976d8b))
* **storage:** stop 044's post-condition claiming harm it does not cause ([#1684](https://github.com/caura-ai/caura/issues/1684)) ([64b3f54](https://github.com/caura-ai/caura/commit/64b3f54d2aac5984a9546746380063af7a324faa))


### Performance

* **extraction:** upsert relations concurrently instead of one POST at a time (09/02 L-37) ([#1543](https://github.com/caura-ai/caura/issues/1543)) ([f99f7bf](https://github.com/caura-ai/caura/commit/f99f7bfaf672f1b953d0d17c198b3a544042f816))
* **recall:** stop shipping the result set twice and the telemetry three times ([#1557](https://github.com/caura-ai/caura/issues/1557)) ([9e7c3bc](https://github.com/caura-ai/caura/commit/9e7c3bc49bc267a1d6eeae00d91754f04c10269b))


### Dependencies

* **actions:** bump the actions group with 6 updates ([#1663](https://github.com/caura-ai/caura/issues/1663)) ([c985da4](https://github.com/caura-ai/caura/commit/c985da430f286b8f6bbf69941f630543a9a3429b))
* **clients:** bump @types/node from 26.5.1 to 26.6.1 in /clients/typescript in the clients-npm-minor-patch group across 1 directory ([#1664](https://github.com/caura-ai/caura/issues/1664)) ([58dc455](https://github.com/caura-ai/caura/commit/58dc455eefbcb7cb9c47e6dff7659da83e42b392))
* **clients:** update ruff requirement from &lt;0.16,&gt;=0.15.4 to &gt;=0.15.4,&lt;0.17 in /clients/python ([#1576](https://github.com/caura-ai/caura/issues/1576)) ([e56ac7e](https://github.com/caura-ai/caura/commit/e56ac7eda0dc456b286ab6011102e8445923e8c3))
* **docker:** bump datadog/serverless-init from `2f498f4` to `f494334` in /core-api ([#1563](https://github.com/caura-ai/caura/issues/1563)) ([ccbf60b](https://github.com/caura-ai/caura/commit/ccbf60b936148b44d29be6ad83084e9007192076))
* **docker:** bump datadog/serverless-init from `2f498f4` to `f494334` in /core-operations ([#1564](https://github.com/caura-ai/caura/issues/1564)) ([5dbe7fb](https://github.com/caura-ai/caura/commit/5dbe7fb6971b38630a88f1e57079bd14ba4554ae))
* **docker:** bump datadog/serverless-init from `2f498f4` to `f494334` in /core-worker ([#1565](https://github.com/caura-ai/caura/issues/1565)) ([04f6b7b](https://github.com/caura-ai/caura/commit/04f6b7b92621dd859abfdc3bfb597188f1d576f7))
* **plugin:** bump @types/node from 26.5.1 to 26.6.1 in /plugin in the npm-minor-patch group ([#1658](https://github.com/caura-ai/caura/issues/1658)) ([b4c43f2](https://github.com/caura-ai/caura/commit/b4c43f2620ac9e275630fbe47f5e344e5c911f2d))
* update cachetools requirement from &gt;=7.1.8 to &gt;=7.2.0 ([#1661](https://github.com/caura-ai/caura/issues/1661)) ([273ac33](https://github.com/caura-ai/caura/commit/273ac3397911b091a4553588a45886682990f47b))
* update google-cloud-aiplatform requirement from &lt;3,&gt;=2.1.0 to &gt;=2.1.3,&lt;3 ([#1660](https://github.com/caura-ai/caura/issues/1660)) ([140a67a](https://github.com/caura-ai/caura/commit/140a67a2bf052e6d3c0f11ac8f2bc30104711b02))
* update httpx requirement from &lt;1,&gt;=0.27 to &gt;=0.28.1,&lt;1 ([#1566](https://github.com/caura-ai/caura/issues/1566)) ([b3bd76d](https://github.com/caura-ai/caura/commit/b3bd76d2684b00d9962828afdc421385afc1f373))
* update python-dateutil requirement from &lt;3,&gt;=2.8 to &gt;=2.9.0.post0,&lt;3 ([#1567](https://github.com/caura-ai/caura/issues/1567)) ([1871882](https://github.com/caura-ai/caura/commit/187188250fd38ae31f8a18e0a6974e8435840bc0))
* update sentry-sdk requirement from &lt;3,&gt;=2.69.1 to &gt;=2.69.2,&lt;3 ([#1662](https://github.com/caura-ai/caura/issues/1662)) ([bd4135e](https://github.com/caura-ai/caura/commit/bd4135e42fc780c2952a733cbc6f3de573e1cfa5))
* update uvicorn requirement from &lt;1,&gt;=0.52.4 to &gt;=0.53.0,&lt;1 ([#1659](https://github.com/caura-ai/caura/issues/1659)) ([71c48de](https://github.com/caura-ai/caura/commit/71c48dec967fbd76beda63268bdb9f35a19a4c5e))


### Reverts

* "fix(storage): apply the cross-link threshold outside the LIMIT" ([#1639](https://github.com/caura-ai/caura/issues/1639)) ([c06f215](https://github.com/caura-ai/caura/commit/c06f2151e0f3fd4b923952c60b28de1f236c9f84))


### Documentation

* align setup and agent guides with live contracts ([#1643](https://github.com/caura-ai/caura/issues/1643)) ([c52d517](https://github.com/caura-ai/caura/commit/c52d517f52db3a644f7308b5d40d1df60da10143))
* **api:** correct the fleet-less recall claim and name all four scope axes (ax-0917-m-19/m-20) ([#1697](https://github.com/caura-ai/caura/issues/1697)) ([8b235f7](https://github.com/caura-ai/caura/commit/8b235f7459bcedfff81c466e33534ce1145b66ff))
* **documents:** disclose that a doc write mints a memory (ax-0917-m-15) ([#1695](https://github.com/caura-ai/caura/issues/1695)) ([005e607](https://github.com/caura-ai/caura/commit/005e607a4c07ecd3dfe8a795354251c7f106498a))
* **rebrand:** classify remaining legacy names ([#1674](https://github.com/caura-ai/caura/issues/1674)) ([0d2d077](https://github.com/caura-ai/caura/commit/0d2d07794475cbecb2201360091b84569725c54a))
* **rebrand:** classify skill and migration legacy names ([#1671](https://github.com/caura-ai/caura/issues/1671)) ([87f9bde](https://github.com/caura-ai/caura/commit/87f9bdeba16a5df69b5095efa09e3c1e15cf773a))
* **search:** six cosine renders were two evaluations per row, not six ([#1685](https://github.com/caura-ai/caura/issues/1685)) ([e31b18c](https://github.com/caura-ai/caura/commit/e31b18c0c06e8c482fe57a8838099eb63056a9f5))

## [3.17.2](https://github.com/caura-ai/caura/compare/backend-v3.17.1...backend-v3.17.2) (2026-09-19)


### Bug Fixes

* **bulk:** flag a deferred embedding so bulk callers can see it (ax-0917-h-06) ([#1628](https://github.com/caura-ai/caura/issues/1628)) ([c263ddb](https://github.com/caura-ai/caura/commit/c263ddbc2a854770bd8f61fe5702b867b47d9324))
* **documents:** let GET accept the `id` that POST returns (ax-0917-h-07) ([#1626](https://github.com/caura-ai/caura/issues/1626)) ([fd3a3f8](https://github.com/caura-ai/caura/commit/fd3a3f88c3dcc03cf21de992ce3fc0292c69b63b))
* **documents:** say when a document is unsearchable instead of returning a bare 0 (ax-0917-h-08) ([#1627](https://github.com/caura-ai/caura/issues/1627)) ([4a75aef](https://github.com/caura-ai/caura/commit/4a75aefc670e6cffe0bf3c0052055fe7ec4e5c51))
* **storage:** apply the cross-link threshold outside the LIMIT, not inside it ([#1635](https://github.com/caura-ai/caura/issues/1635)) ([c02e578](https://github.com/caura-ai/caura/commit/c02e578320ff73bb50d9d4ee9e6deea6e9569190))


### Performance

* **mcp:** stop pretty-printing and ASCII-escaping MCP responses ([#1631](https://github.com/caura-ai/caura/issues/1631)) ([721038d](https://github.com/caura-ai/caura/commit/721038d8fe1a0b04ecf05e0c63287293ba57634a))

## [3.17.1](https://github.com/caura-ai/caura/compare/backend-v3.17.0...backend-v3.17.1) (2026-09-19)


### Bug Fixes

* **core-api:** send exactly one heartbeat per container and fail loudly on a bad collector URL ([#1623](https://github.com/caura-ai/caura/issues/1623)) ([a9f417b](https://github.com/caura-ai/caura/commit/a9f417b49ada2a498d022b71f9e872799efaab94))

## [3.17.0](https://github.com/caura-ai/caura/compare/backend-v3.16.3...backend-v3.17.0) (2026-09-19)


### Features

* **clients:** identify the SDK with a User-Agent header ([#1561](https://github.com/caura-ai/caura/issues/1561)) ([42e537b](https://github.com/caura-ai/caura/commit/42e537b23bcdda8d5e0ae4335218c0490baed40c))
* **core-api:** send an anonymous daily heartbeat from self-hosted servers ([#1577](https://github.com/caura-ai/caura/issues/1577)) ([35ef4ca](https://github.com/caura-ai/caura/commit/35ef4ca2a0884c31c7a56c6e3962eb78e4ead82e))
* **plugin:** identify the plugin with a User-Agent header ([#1578](https://github.com/caura-ai/caura/issues/1578)) ([3cdb2f7](https://github.com/caura-ai/caura/commit/3cdb2f73e6a2ead2a2d4de23b70fcb9683d4d734))


### Bug Fixes

* **clients:** wrap network failures in the SDK error hierarchy ([#1588](https://github.com/caura-ai/caura/issues/1588)) ([99ee1ea](https://github.com/caura-ai/caura/commit/99ee1eae25063906cb5eef247eaaeb97a5645c43))
* **events:** make a failed publish visible to the platform, not just the SDK ([#1617](https://github.com/caura-ai/caura/issues/1617)) ([f26e45d](https://github.com/caura-ai/caura/commit/f26e45d5e4dceb47161a0b3a62f6bb36dd4d7bfa))
* **storage:** name the phase when cross-link discovery times out ([#1620](https://github.com/caura-ai/caura/issues/1620)) ([7d3fbcb](https://github.com/caura-ai/caura/commit/7d3fbcbd3f5452cbaf73c06b7832535449a3a28e))


### Dependencies

* update alembic requirement from &lt;2,&gt;=1.19.1 to &gt;=1.20.0,&lt;2 ([#1569](https://github.com/caura-ai/caura/issues/1569)) ([3f07940](https://github.com/caura-ai/caura/commit/3f079409f339baf10370586a0cd20cd9cde5df46))
* update google-cloud-aiplatform requirement from &lt;3,&gt;=2.0.1 to &gt;=2.1.0,&lt;3 ([#1570](https://github.com/caura-ai/caura/issues/1570)) ([132981b](https://github.com/caura-ai/caura/commit/132981b437a3c6bf61ae78e966639c5773ed00a2))


### Documentation

* **clients:** make the PyPI pages answer what Caura is and how to use it ([#1587](https://github.com/caura-ai/caura/issues/1587)) ([f5e4c5c](https://github.com/caura-ai/caura/commit/f5e4c5c354317f73a6833498d52414b4d0b28013))


### Code Refactoring

* **storage:** drop three zero-caller service methods, and gate the topic registry ([#1618](https://github.com/caura-ai/caura/issues/1618)) ([1c206e0](https://github.com/caura-ai/caura/commit/1c206e0b0354f6b933248a7afad88abd99fb9547))

## [3.16.3](https://github.com/caura-ai/caura/compare/backend-v3.16.2...backend-v3.16.3) (2026-09-19)


### Bug Fixes

* **api:** three operations that reported success for something else ([#1612](https://github.com/caura-ai/caura/issues/1612)) ([4bc3e15](https://github.com/caura-ai/caura/commit/4bc3e15bf75059bdbfdd930223c1005884e8337e))
* **events:** close the gaps between what the bus promises and what it does ([#1611](https://github.com/caura-ai/caura/issues/1611)) ([e93cf2d](https://github.com/caura-ai/caura/commit/e93cf2d8cba2226787636091f6dca27e6e6c2f5d))
* **events:** log the lease keeper's escapes instead of suppressing them ([#1607](https://github.com/caura-ai/caura/issues/1607)) ([cad6014](https://github.com/caura-ai/caura/commit/cad60141bb6456bbeda2114fdf7a3edf90c606c8))
* **lifecycle:** unpair entity-link from crystallize, and give cross-link a budget it can name ([#1604](https://github.com/caura-ai/caura/issues/1604)) ([a87663f](https://github.com/caura-ai/caura/commit/a87663f8850b435d9accba5fe448389212aa0d57))
* **migrations:** stop reporting work that was never done ([#1608](https://github.com/caura-ai/caura/issues/1608)) ([7741e37](https://github.com/caura-ai/caura/commit/7741e373cd56aa49457603d01a669da3dced13fb))
* **quickstart:** stop publishing default credentials, and delete a control surface that controls nothing ([#1613](https://github.com/caura-ai/caura/issues/1613)) ([fd51860](https://github.com/caura-ai/caura/commit/fd5186052994677bb7275172c64990a3e5e75b44))
* **scripts:** repair developer tooling that cannot run as shipped ([#1610](https://github.com/caura-ai/caura/issues/1610)) ([911b62b](https://github.com/caura-ai/caura/commit/911b62ba93151cf34eadb90bb8138f3adc8617a2))

## [3.16.2](https://github.com/caura-ai/caura/compare/backend-v3.16.1...backend-v3.16.2) (2026-09-18)


### Bug Fixes

* **dead-code:** remove declarations that describe a contract the code lacks ([#1605](https://github.com/caura-ai/caura/issues/1605)) ([4f66f02](https://github.com/caura-ai/caura/commit/4f66f02709fcce8be9fd794babb172021a7710cc))

## [3.16.1](https://github.com/caura-ai/caura/compare/backend-v3.16.0...backend-v3.16.1) (2026-09-18)


### Bug Fixes

* **core-storage-api:** make POSTGRES_REQUIRE_SSL real, and stop .env.example overriding the pool baseline ([#1595](https://github.com/caura-ai/caura/issues/1595)) ([5aafb8a](https://github.com/caura-ai/caura/commit/5aafb8ae3687f2cb9b686c33d3a912b02deed330))
* **core-storage-api:** make status writes respect soft-delete, and the org purge report what it deletes ([#1594](https://github.com/caura-ai/caura/issues/1594)) ([781a5be](https://github.com/caura-ai/caura/commit/781a5bebfacc72223f682e824406fa64beeb8e43))
* **dead-code:** drop four unreachable helpers, and make IS_STANDALONE reach the flag it names ([#1600](https://github.com/caura-ai/caura/issues/1600)) ([b52f88e](https://github.com/caura-ai/caura/commit/b52f88eeb00cdd395600c560b24c7cc8b8f2f0d1))
* **events:** hold the Pub/Sub lease while a batch drains, instead of letting finished work redeliver ([#1592](https://github.com/caura-ai/caura/issues/1592)) ([479dcf6](https://github.com/caura-ai/caura/commit/479dcf629e74e8dccea75420cad76a6aa3790c38))
* **reports:** delete the dead report_type filter, make fleet_id on /reports/latest real ([#1599](https://github.com/caura-ai/caura/issues/1599)) ([7811a33](https://github.com/caura-ai/caura/commit/7811a334f11e226819e1ed2d7febe490d7635d7f))


### Dependencies

* update pydantic requirement from &lt;3,&gt;=2.0 to &gt;=2.13.5,&lt;3 ([#1571](https://github.com/caura-ai/caura/issues/1571)) ([6fe9fdb](https://github.com/caura-ai/caura/commit/6fe9fdb926f39ef4c7e374d0448d084d301fdb8e))

## [3.16.0](https://github.com/caura-ai/caura/compare/backend-v3.15.1...backend-v3.16.0) (2026-09-18)


### Features

* **clients:** map HTTP 429 to RateLimitError ([#1139](https://github.com/caura-ai/caura/issues/1139)) ([67a6f66](https://github.com/caura-ai/caura/commit/67a6f66d48392c0f845b2ba3c063c4a45e36bf01))


### Bug Fixes

* **api:** honor documented route parameters and validate request bodies ([#1572](https://github.com/caura-ai/caura/issues/1572)) ([172e54f](https://github.com/caura-ai/caura/commit/172e54fc123275c236cfd179b1438e2356dabac8))
* **ci:** say when a review runs without recalled guidance ([#1581](https://github.com/caura-ai/caura/issues/1581)) ([030c7aa](https://github.com/caura-ai/caura/commit/030c7aa639a87357ca76225639bfcadb9665ba58))
* **client-typescript:** recall() silently drops caller extras that write() and search() forward ([#1467](https://github.com/caura-ai/caura/issues/1467)) ([141926a](https://github.com/caura-ai/caura/commit/141926a67e3dcb59b0a84006b3565fa6645a67b7))
* **clients:** validate recall() response body before parsing ([#1243](https://github.com/caura-ai/caura/issues/1243)) ([c25d91a](https://github.com/caura-ai/caura/commit/c25d91ab9c2fe4421ad29d9a306418eb3e8fc0af))
* **core-api:** bound the fleet heartbeat's per-agent storage fan-out ([#1583](https://github.com/caura-ai/caura/issues/1583)) ([0434fa3](https://github.com/caura-ai/caura/commit/0434fa396f9039b8289205d8d2cf0b4e9726f6b9))
* **core-api:** make the update path's derived state follow the write ([#1555](https://github.com/caura-ai/caura/issues/1555)) ([17d1995](https://github.com/caura-ai/caura/commit/17d199548daa79939061f2d87358e9a2d326b4d3))
* **core-api:** make the write path discover a duplicate before it pays for one ([#1559](https://github.com/caura-ai/caura/issues/1559)) ([612aadc](https://github.com/caura-ai/caura/commit/612aadcc2ac8fed683c300fd9a895e398690f21b))
* **core-api:** report the write path's background work honestly ([#1560](https://github.com/caura-ai/caura/issues/1560)) ([331ecf7](https://github.com/caura-ai/caura/commit/331ecf73bf163366997a018beebce945fec2682d))
* **core-api:** stop losing and double-counting in-flight work at shutdown ([#1580](https://github.com/caura-ai/caura/issues/1580)) ([a1b0d92](https://github.com/caura-ai/caura/commit/a1b0d924c00cf082bfa77622ae6c712471a98072))
* **core-storage-api:** make audit and entity read paths answer the question asked ([#1586](https://github.com/caura-ai/caura/issues/1586)) ([28fa1c8](https://github.com/caura-ai/caura/commit/28fa1c87a98a52c20588728f3bf900874ec93a9b))
* **core-worker:** stop the deferred enricher overwriting lifecycle state and caller tags ([#1584](https://github.com/caura-ai/caura/issues/1584)) ([262d29e](https://github.com/caura-ai/caura/commit/262d29ee9772f418910e08df9b785173ce87e377))
* **enrichment:** honour the caller's metadata on every write path, not one ([#1585](https://github.com/caura-ai/caura/issues/1585)) ([f0f8a0c](https://github.com/caura-ai/caura/commit/f0f8a0c0ccb964b360aa1dca44f4170455650ba8))
* **plugin:** create openclaw.json so a fresh install has callable tools ([#1556](https://github.com/caura-ai/caura/issues/1556)) ([9df2379](https://github.com/caura-ai/caura/commit/9df2379ad41df98ba1b791d3208a7a7056f1dd8a))


### Dependencies

* **actions:** bump codecov/codecov-action from 7.0.0 to 7.1.0 in the actions group across 1 directory ([#1573](https://github.com/caura-ai/caura/issues/1573)) ([8a55e61](https://github.com/caura-ai/caura/commit/8a55e61f7a2ae638648b7d8b22945d0655ccd9a2))
* bump the uv-minor-patch group across 2 directories with 2 updates ([#1574](https://github.com/caura-ai/caura/issues/1574)) ([23db93d](https://github.com/caura-ai/caura/commit/23db93d6381b3005aae50ebb474bd30c31c8982f))
* **clients:** bump the clients-npm-majors group across 1 directory with 2 updates ([#1575](https://github.com/caura-ai/caura/issues/1575)) ([c7cb850](https://github.com/caura-ai/caura/commit/c7cb8501fadceb491f69f3be9d7f5e4b8b5e72c1))
* **docker:** bump datadog/serverless-init from `2f498f4` to `f494334` in /core-storage-api ([#1568](https://github.com/caura-ai/caura/issues/1568)) ([35102dc](https://github.com/caura-ai/caura/commit/35102dcbebf39f43c1a560eceb65a3f3782e5cd6))


### Documentation

* add a docs/ index and link plugin-upgrade.md ([#1409](https://github.com/caura-ai/caura/issues/1409)) ([cc4387d](https://github.com/caura-ai/caura/commit/cc4387da69c40221bcc06fdebcb6aa504f30a02c))

## [3.15.1](https://github.com/caura-ai/caura/compare/backend-v3.15.0...backend-v3.15.1) (2026-09-17)


### Bug Fixes

* **core-api:** close five surface-parity and authz gaps on MCP and /memories/count ([#1552](https://github.com/caura-ai/caura/issues/1552)) ([8619e9c](https://github.com/caura-ai/caura/commit/8619e9c08163b91b63120af4e1c77de3b73d2c4f))
* **core-api:** make short-term memory report what actually happened ([#1554](https://github.com/caura-ai/caura/issues/1554)) ([190e319](https://github.com/caura-ai/caura/commit/190e31962b924d285fd76d6331529966743dad85))

## [3.15.0](https://github.com/caura-ai/caura/compare/backend-v3.14.0...backend-v3.15.0) (2026-09-17)


### Features

* **lifecycle:** republish audit rows the fanout stranded ([#1549](https://github.com/caura-ai/caura/issues/1549)) ([27646ff](https://github.com/caura-ai/caura/commit/27646ffe98e6f199c4c25a5f2b80e773b0ea47ce))


### Bug Fixes

* **common:** type _dd_tracer as Tracer | None ([#1551](https://github.com/caura-ai/caura/issues/1551)) ([ff25d19](https://github.com/caura-ai/caura/commit/ff25d196bd93a19b5af3218d72b34b2be945379d))

## [3.14.0](https://github.com/caura-ai/caura/compare/backend-v3.13.0...backend-v3.14.0) (2026-09-16)


### Features

* **operations:** lease each scheduled tick so replicas fire it once ([#1546](https://github.com/caura-ai/caura/issues/1546)) ([c1d21a6](https://github.com/caura-ai/caura/commit/c1d21a6bdc1a242c9c8c6b1c8f3398ff486228f0))

## [3.13.0](https://github.com/caura-ai/caura/compare/backend-v3.12.5...backend-v3.13.0) (2026-09-16)


### Features

* **ratchet:** add the absence-assertion marker ([#1544](https://github.com/caura-ai/caura/issues/1544)) ([2ab011a](https://github.com/caura-ai/caura/commit/2ab011ab75fe31264d32abeb5c7e65aabf2ebddc))


### Bug Fixes

* **forge:** don't re-buy the mining half when promotion blips (09/02 L-34) ([#1539](https://github.com/caura-ai/caura/issues/1539)) ([2a9a78c](https://github.com/caura-ai/caura/commit/2a9a78cebda22315ee885dc3c08158f2583dbf24))


### Documentation

* **benchmarks:** publish the September LongMemEval run, 72.5% -&gt; 92.2% ([#1545](https://github.com/caura-ai/caura/issues/1545)) ([ccd11eb](https://github.com/caura-ai/caura/commit/ccd11eb85d15dc936a2ba2f6abaa60f47e323162))

## [3.12.5](https://github.com/caura-ai/caura/compare/backend-v3.12.4...backend-v3.12.5) (2026-09-16)


### Bug Fixes

* **forge:** read the primary for the clobber guard and same-tick promotion (09/02 L-33) ([#1538](https://github.com/caura-ai/caura/issues/1538)) ([276d857](https://github.com/caura-ai/caura/commit/276d857eccd7b44fe5ab4a2d64fc35187fff36a0))
* **ingest:** actually embed the parent batch summary (09/02 M-45) ([#1528](https://github.com/caura-ai/caura/issues/1528)) ([f589592](https://github.com/caura-ai/caura/commit/f58959262c7abe8ba17ec7a75f288d27f2dc77ab))
* **ingest:** enforce the token cap the paragraph splitter promises (09/02 M-41) ([#1523](https://github.com/caura-ai/caura/issues/1523)) ([07cfc0a](https://github.com/caura-ai/caura/commit/07cfc0a90e80ebee1f9be9d16b6a55de861c0fce))
* **ingest:** stop minting server-reserved memory types from caller content (09/02 M-42) ([#1533](https://github.com/caura-ai/caura/issues/1533)) ([c660aab](https://github.com/caura-ai/caura/commit/c660aabc71115502a70054cdba8a47298b5b7a53))
* **interview:** contain a tenant's settings failure so the sweep finishes (09/02 M-15) ([#1535](https://github.com/caura-ai/caura/issues/1535)) ([e8d1ec7](https://github.com/caura-ai/caura/commit/e8d1ec7e7a3119f20dc2e3ef7a9d2c91bad5d4bc))
* **operations:** wait out core-api's request budget instead of racing it ([#1540](https://github.com/caura-ai/caura/issues/1540)) ([50442c5](https://github.com/caura-ai/caura/commit/50442c5bba076f7212e574751b63e67dd62626c0))
* **outcome:** window contradiction evidence on the status flip, not creation (09/02 M-55) ([#1537](https://github.com/caura-ai/caura/issues/1537)) ([ac7ffb8](https://github.com/caura-ai/caura/commit/ac7ffb8c939fc2fec13a69408baea891387ee698))

## [3.12.4](https://github.com/caura-ai/caura/compare/backend-v3.12.3...backend-v3.12.4) (2026-09-15)


### Bug Fixes

* **reports:** filter the canonical smoke-probe title too ([#1531](https://github.com/caura-ai/caura/issues/1531)) ([a908a60](https://github.com/caura-ai/caura/commit/a908a60b2caa0b79707f2aac53d0d23001753337))

## [3.12.3](https://github.com/caura-ai/caura/compare/backend-v3.12.2...backend-v3.12.3) (2026-09-15)


### Bug Fixes

* **lifecycle:** nack a flaked skip-write instead of stranding the audit row ([#1530](https://github.com/caura-ai/caura/issues/1530)) ([840c625](https://github.com/caura-ai/caura/commit/840c62589f451fbbd0b2f5b388683304064035cf))


### Dependencies

* update sentry-sdk requirement from &lt;3,&gt;=2.68.1 to &gt;=2.69.1,&lt;3 ([#1485](https://github.com/caura-ai/caura/issues/1485)) ([db84053](https://github.com/caura-ai/caura/commit/db84053c2ed5846e0cdeb87f26a3f408a3de502f))

## [3.12.2](https://github.com/caura-ai/caura/compare/backend-v3.12.1...backend-v3.12.2) (2026-09-15)


### Bug Fixes

* **governance:** stop the SSN rule matching invoice numbers and ZIP+4 (09/02 M-03) ([#1521](https://github.com/caura-ai/caura/issues/1521)) ([6f829f2](https://github.com/caura-ai/caura/commit/6f829f296ec76fa1ac207a008cb9a4adcf961c0c))
* **llm:** resolve models per provider so the per-service knobs work and Gemini stops 404ing (09/02 M-10, M-11) ([#1522](https://github.com/caura-ai/caura/issues/1522)) ([a8cca8a](https://github.com/caura-ai/caura/commit/a8cca8a8e5ffba53d40dd577740dd47e51556950))


### Dependencies

* update cryptography requirement from &gt;=42.0 to &gt;=50.0.1 ([#1486](https://github.com/caura-ai/caura/issues/1486)) ([e05552b](https://github.com/caura-ai/caura/commit/e05552bf6f5e3b78f17c68eb1b8262b7a918747b))

## [3.12.1](https://github.com/caura-ai/caura/compare/backend-v3.12.0...backend-v3.12.1) (2026-09-15)


### Bug Fixes

* **lifecycle:** bound the fanout across actions, and stop hiding dropped orgs ([#1525](https://github.com/caura-ai/caura/issues/1525)) ([3ccfa2e](https://github.com/caura-ai/caura/commit/3ccfa2efd92689f33d5f0509e7307590767b5903))

## [3.12.0](https://github.com/caura-ai/caura/compare/backend-v3.11.0...backend-v3.12.0) (2026-09-15)


### Features

* **crystallizer:** activity-gate the sweep and make its cadence configurable (A72, third ground) ([#1509](https://github.com/caura-ai/caura/issues/1509)) ([43c7e6a](https://github.com/caura-ai/caura/commit/43c7e6a0d827e6e6371920debfeb24ec7625b551))
* **triple:** resolve proper-noun subjects by lookup so the subject column fills (A59) ([#1514](https://github.com/caura-ai/caura/issues/1514)) ([34d37a7](https://github.com/caura-ai/caura/commit/34d37a7238e5c17059441aaa6b512b4e5e52acf2))


### Bug Fixes

* **crystallizer:** send duration_ms so the publish-failure recovery can't wedge the report (09/02 M-38) ([#1518](https://github.com/caura-ai/caura/issues/1518)) ([d9b6b7a](https://github.com/caura-ai/caura/commit/d9b6b7a7c3e4571f6d725a5a243a2a4aebf15cd7))
* **ingest:** stop serving a partial extraction as the cached complete one (09/02 M-44) ([#1516](https://github.com/caura-ai/caura/issues/1516)) ([cadddb9](https://github.com/caura-ai/caura/commit/cadddb9372eaec557f5751cf30a8ff63c929ca0b))
* **llm:** cache OpenAI providers so every call stops minting an unclosed pool (09/02 M-36) ([#1520](https://github.com/caura-ai/caura/issues/1520)) ([3a2974d](https://github.com/caura-ai/caura/commit/3a2974d304d4249b1d5f958bdf6009b005091fda))
* **scripts:** route forge_dry_run through storage instead of the deleted DB pool (09/02 M-07) ([#1519](https://github.com/caura-ai/caura/issues/1519)) ([1c6f6cb](https://github.com/caura-ai/caura/commit/1c6f6cbb69882d52a69988cd89d48bf77c2a6aec))
* **triple:** stop reporting sentence openers as missing subject entities (A59) ([#1515](https://github.com/caura-ai/caura/issues/1515)) ([fecdb0d](https://github.com/caura-ai/caura/commit/fecdb0df3477e85d8c8c14d96585d3ce2cd12c0b))


### Dependencies

* update fastapi requirement from &lt;1,&gt;=0.115 to &gt;=0.141.1,&lt;1 ([#1487](https://github.com/caura-ai/caura/issues/1487)) ([b73e670](https://github.com/caura-ai/caura/commit/b73e6701da3ef4106605c42b8eb86e5a6403c52a))


### Documentation

* **forge-cron:** correct the fanout URL prefix and the dedup window (09/02 M-69, M-70) ([#1517](https://github.com/caura-ai/caura/issues/1517)) ([7bc22d4](https://github.com/caura-ai/caura/commit/7bc22d4f6a0d7a2605474e76efc066e0a0276657))

## [3.11.0](https://github.com/caura-ai/caura/compare/backend-v3.10.1...backend-v3.11.0) (2026-09-14)


### Features

* **crystallizer:** let a tenant retune the sweep into the crowding band (A72) ([#1508](https://github.com/caura-ai/caura/issues/1508)) ([755b673](https://github.com/caura-ai/caura/commit/755b673408f62d1b740dfbc5a909377c732f4e24))


### Bug Fixes

* **crystallizer:** actually apply the reports pagination the API advertises (09/02 M-12) ([#1505](https://github.com/caura-ai/caura/issues/1505)) ([53798e4](https://github.com/caura-ai/caura/commit/53798e4216ffd0bd42fc8d10053c7cb74ef11afb))
* **extraction:** record extraction failures instead of only logging them (09/02 M-40) ([#1504](https://github.com/caura-ai/caura/issues/1504)) ([0696f5f](https://github.com/caura-ai/caura/commit/0696f5f81652418b6822248e42774fc16306dfd4))
* **plugin:** evict the least recently used session, not the oldest one (F1) ([#1507](https://github.com/caura-ai/caura/issues/1507)) ([138b2d9](https://github.com/caura-ai/caura/commit/138b2d9ac452ff54e99c227dd099223ed0da24d8))


### Performance

* **contradiction:** fetch every candidate's entity context in one batched pair of calls (m-05) ([#1500](https://github.com/caura-ai/caura/issues/1500)) ([2d6ad69](https://github.com/caura-ai/caura/commit/2d6ad695093bbde2435ee17fff4d46c8a5b17f74))
* **crystallizer:** stop the near-duplicate scan making one round-trip per row and relaying every vector ([#1496](https://github.com/caura-ai/caura/issues/1496)) ([43c5487](https://github.com/caura-ai/caura/commit/43c5487203e6c07f51fc92a7ae1fd73ba8b9892e))


### Dependencies

* **actions:** bump the actions group with 2 updates ([#1489](https://github.com/caura-ai/caura/issues/1489)) ([95f7499](https://github.com/caura-ai/caura/commit/95f74998fcc5fc22e9d3b7c0fc77a23bd937d233))
* update google-genai requirement from &gt;=2.22.0 to &gt;=2.23.0 ([#1484](https://github.com/caura-ai/caura/issues/1484)) ([c789014](https://github.com/caura-ai/caura/commit/c7890145317092fab4602dc848f7cc34474fa516))


### Documentation

* add the Caura Rail SDK to the quick start and agent install guide ([#1501](https://github.com/caura-ai/caura/issues/1501)) ([ff1007a](https://github.com/caura-ai/caura/commit/ff1007a045086f72ccb93d4c4c23e124ea013cf7))

## [3.10.1](https://github.com/caura-ai/caura/compare/backend-v3.10.0...backend-v3.10.1) (2026-09-14)


### Bug Fixes

* **keystones:** tell a caller why the rule set is empty (F9) ([#1497](https://github.com/caura-ai/caura/issues/1497)) ([d9e2eb5](https://github.com/caura-ai/caura/commit/d9e2eb53a22ae94791dd6a0f39173ae0edae80a7))


### Dependencies

* bump sentence-transformers from 5.7.0 to 6.0.1 ([#1491](https://github.com/caura-ai/caura/issues/1491)) ([e5c9bb8](https://github.com/caura-ai/caura/commit/e5c9bb800fc947ff564ac1edfeb7901dcb569472))
* **plugin:** bump @types/node from 26.4.1 to 26.5.1 in /plugin in the npm-minor-patch group ([#1482](https://github.com/caura-ai/caura/issues/1482)) ([5caf8ef](https://github.com/caura-ai/caura/commit/5caf8ef04cffb10e01a7abe2692f5468ea74eff8))

## [3.10.0](https://github.com/caura-ai/caura/compare/backend-v3.9.1...backend-v3.10.0) (2026-09-14)


### Features

* **recall:** gate the boost-feeding bump on a confirmed-use signal (A41) ([#1494](https://github.com/caura-ai/caura/issues/1494)) ([f236f34](https://github.com/caura-ai/caura/commit/f236f34ae46b63031968518bf5951221a0c577b4))


### Bug Fixes

* **bench:** supersession-aware recall for the regression sample — correct supersession no longer reads as a regression (reg-d15) ([#1493](https://github.com/caura-ai/caura/issues/1493)) ([0d5863b](https://github.com/caura-ai/caura/commit/0d5863b787cb20b2fe68cb79945f916d5b931757))
* **extraction:** stop one failed relation disabling the deterministic contradiction path ([#1495](https://github.com/caura-ai/caura/issues/1495)) ([83913d1](https://github.com/caura-ai/caura/commit/83913d1c9492c29b2f9a0e50308b42fb6d4e25ef))


### Performance

* **storage:** stop shipping the embedding + tsvector on every scored-search row ([#1466](https://github.com/caura-ai/caura/issues/1466)) ([79d653c](https://github.com/caura-ai/caura/commit/79d653c3b69731a7177e7d0acfa6d3eb9e65a796))

## [3.9.1](https://github.com/caura-ai/caura/compare/backend-v3.9.0...backend-v3.9.1) (2026-09-12)


### Bug Fixes

* **contradiction:** let the deterministic check run where it was needed (A40) ([#1463](https://github.com/caura-ai/caura/issues/1463)) ([1e2d38d](https://github.com/caura-ai/caura/commit/1e2d38d6cd4da6642fc36425ddf4be4ad7cba99d))

## [3.9.0](https://github.com/caura-ai/caura/compare/backend-v3.8.2...backend-v3.9.0) (2026-09-11)


### Features

* **client-typescript:** add getDocument() ([#1404](https://github.com/caura-ai/caura/issues/1404)) ([#1468](https://github.com/caura-ai/caura/issues/1468)) ([239098f](https://github.com/caura-ai/caura/commit/239098f3c8a1b48d1485a82c53fe836ecb5fd092))

## [3.8.2](https://github.com/caura-ai/caura/compare/backend-v3.8.1...backend-v3.8.2) (2026-09-11)


### Documentation

* fix relative link to README in static/docs/integration-guide.md ([#1406](https://github.com/caura-ai/caura/issues/1406)) ([#1470](https://github.com/caura-ai/caura/issues/1470)) ([552f271](https://github.com/caura-ai/caura/commit/552f27161483249c3ef2e29bc2aa7c644c0955e8))

## [3.8.1](https://github.com/caura-ai/caura/compare/backend-v3.8.0...backend-v3.8.1) (2026-09-11)


### Bug Fixes

* **api:** give every auth refusal a code that names the reason (C32) ([#1464](https://github.com/caura-ai/caura/issues/1464)) ([1a8cd24](https://github.com/caura-ai/caura/commit/1a8cd245edf5a08ff4f659548198f29388061eb2))

## [3.8.0](https://github.com/caura-ai/caura/compare/backend-v3.7.0...backend-v3.8.0) (2026-09-10)


### Features

* **search:** ANN-pool shadow mode, D12 arm provenance, pool-selector validation (HNSW plan PR3) ([#1460](https://github.com/caura-ai/caura/issues/1460)) ([84c4b62](https://github.com/caura-ai/caura/commit/84c4b62df8ae3986a377d0cd4568ddc94e3dc5d8))
* **search:** freshness_reference — As-Of Recall for backfilled corpora ([#1471](https://github.com/caura-ai/caura/issues/1471)) ([c13b720](https://github.com/caura-ai/caura/commit/c13b720336bdcf926d6dc43fb93347693570ec69))


### Performance

* **contradiction:** admission-gate detection passes so stacked bursts queue instead of stampeding (A19) ([#1461](https://github.com/caura-ai/caura/issues/1461)) ([731ba53](https://github.com/caura-ai/caura/commit/731ba53f067d53613c60d7fab041d22e72bb458c))

## [3.7.0](https://github.com/caura-ai/caura/compare/backend-v3.6.3...backend-v3.7.0) (2026-09-10)


### Features

* **bulk:** one contradiction pass per subject on a coherent batch (A73) ([#1455](https://github.com/caura-ai/caura/issues/1455)) ([bb74b9b](https://github.com/caura-ai/caura/commit/bb74b9b15bad9c60717c3875b75d7b8c53412101))
* **dedup:** merge a same-claim near-duplicate instead of appending beside it (A71) ([#1433](https://github.com/caura-ai/caura/issues/1433)) ([350c3ab](https://github.com/caura-ai/caura/commit/350c3ab21944a4c4f01b7b85a68e1f382043a6b3))
* **extraction:** write back the predicate so the RDF path can fire (A65 groundwork) ([#1458](https://github.com/caura-ai/caura/issues/1458)) ([92eb5b5](https://github.com/caura-ai/caura/commit/92eb5b5e2482ffb113345a577b36234f993db6b4))
* **search:** opt-in ANN candidate pool — HNSW finally serves the primary path (HNSW plan PR2) ([#1448](https://github.com/caura-ai/caura/issues/1448)) ([382c060](https://github.com/caura-ai/caura/commit/382c0607efc68dfefe99458a04abf13cd4ca89d2))


### Bug Fixes

* **contradiction:** stop a paraphrased predicate hiding a real contradiction (A36) ([#1462](https://github.com/caura-ai/caura/issues/1462)) ([051a02e](https://github.com/caura-ai/caura/commit/051a02e8715055357de0b89ddbfbd3bf9e0ae949))
* **memory:** populate is_inferred so the invariant that reads it can fire (A62) ([#1457](https://github.com/caura-ai/caura/issues/1457)) ([6cb951c](https://github.com/caura-ai/caura/commit/6cb951c3f161a799fd7128df33b5b3f6a8a497ac))
* **search:** fall back to hop-0 seeds when expand_graph fails for all fleets ([#1444](https://github.com/caura-ai/caura/issues/1444)) ([769d9de](https://github.com/caura-ai/caura/commit/769d9defab30f81b9bb2ad9b959fe1a5428d0570))


### Documentation

* **openapi:** declare recall_raw on RecallDiagnostic (oss-0902-l-16) ([#1443](https://github.com/caura-ai/caura/issues/1443)) ([3768862](https://github.com/caura-ai/caura/commit/37688623aeffd347bb5b76568807245f85a9b870))

## [3.6.3](https://github.com/caura-ai/caura/compare/backend-v3.6.2...backend-v3.6.3) (2026-09-09)


### Documentation

* reconcile remaining marker records ([#1452](https://github.com/caura-ai/caura/issues/1452)) ([0b4ad54](https://github.com/caura-ai/caura/commit/0b4ad54c948a5f1f624b3188c815f15a205d0b79))

## [3.6.2](https://github.com/caura-ai/caura/compare/backend-v3.6.1...backend-v3.6.2) (2026-09-09)


### Documentation

* refresh rebrand sunset status ([#1449](https://github.com/caura-ai/caura/issues/1449)) ([4aa838c](https://github.com/caura-ai/caura/commit/4aa838c861432d31a46ba042806235f0caa56726))

## [3.6.1](https://github.com/caura-ai/caura/compare/backend-v3.6.0...backend-v3.6.1) (2026-09-09)


### Bug Fixes

* **search:** hold the per-tenant storage bulkhead on the entity-lookup fall-through (oss-0814-l-06) ([#1442](https://github.com/caura-ai/caura/issues/1442)) ([5ac5111](https://github.com/caura-ai/caura/commit/5ac511162f553dd7bb374eeb5e434b10370ae7e8))


### Dependencies

* bump the uv-majors group across 1 directory with 3 updates ([#1446](https://github.com/caura-ai/caura/issues/1446)) ([d0f20b2](https://github.com/caura-ai/caura/commit/d0f20b249ffca78a02f653dc8357cf94019b1606))

## [3.6.0](https://github.com/caura-ai/caura/compare/backend-v3.5.0...backend-v3.6.0) (2026-09-09)


### Features

* **mcp:** migrate core-api to MCP Python SDK v2, serving both protocol eras ([#682](https://github.com/caura-ai/caura/issues/682)) ([c021c15](https://github.com/caura-ai/caura/commit/c021c155d65cb0f8296de5eefca959f399b8bd6a))


### Bug Fixes

* **api:** rate-limit and slot-gate POST /stm/promote like POST /memories ([#1425](https://github.com/caura-ai/caura/issues/1425)) ([ce24332](https://github.com/caura-ai/caura/commit/ce2433292965c2130a13386dfe768f19552dcde7))
* **api:** settings derive admin from is_admin; pin PUT /settings as a mitigation route ([#1426](https://github.com/caura-ai/caura/issues/1426)) ([068edd6](https://github.com/caura-ai/caura/commit/068edd6d09ec89ef8caded1bf8e8cfd8baefd3ff))
* **search:** budget and label successor injection (D16) ([#1439](https://github.com/caura-ai/caura/issues/1439)) ([b17771f](https://github.com/caura-ai/caura/commit/b17771f5ebf65aaec3fda67533b1301ace31b094))


### Performance

* **search:** compute scored-search primitives once via a fenced ingredients CTE (HNSW plan PR1) ([#1429](https://github.com/caura-ai/caura/issues/1429)) ([fef5b3d](https://github.com/caura-ai/caura/commit/fef5b3de9c01331204e2f7bd879563b72d8f5a5a))


### Documentation

* remove safe legacy-name prose ([#1437](https://github.com/caura-ai/caura/issues/1437)) ([719121b](https://github.com/caura-ai/caura/commit/719121b85e5453b4d2933e4e44d8b8faa1c047eb))

## [3.5.0](https://github.com/caura-ai/caura/compare/backend-v3.4.1...backend-v3.5.0) (2026-09-09)


### Features

* **consumer:** fan out atomic facts on the deferred path (A70 step 2b) ([#1430](https://github.com/caura-ai/caura/issues/1430)) ([2a88514](https://github.com/caura-ai/caura/commit/2a88514de769df4f666627cf9712314daa7ad578))


### Bug Fixes

* **crystallizer:** stop the sweep destroying knowledge, re-paying LLM calls, and mislabelling fleet scope ([#1414](https://github.com/caura-ai/caura/issues/1414)) ([2c1df96](https://github.com/caura-ai/caura/commit/2c1df9658b6fd51ff76dc9abb2410288e0966931))
* **embedding:** cache LocalEmbedding per model so the local provider stops reloading the model on every request ([#1420](https://github.com/caura-ai/caura/issues/1420)) ([d71250d](https://github.com/caura-ai/caura/commit/d71250d4f52c816c5638d7b49560e848b20adc7b))
* **embedding:** unify the EMBEDDING_PROVIDER default and stop silent fake-vector persistence ([#1423](https://github.com/caura-ai/caura/issues/1423)) ([429e86c](https://github.com/caura-ai/caura/commit/429e86cb2a313692d8d41715c5d883952510c6d4))
* **ingest:** stop dropping CJK facts, honour the cache contract, delete a dead constant ([#1418](https://github.com/caura-ai/caura/issues/1418)) ([4dd83af](https://github.com/caura-ai/caura/commit/4dd83afc07b267695c3066b723c049eb97b25cde))
* narrow the Path C revert, drop three unreachable builders, clamp the interviewer flag ([#1419](https://github.com/caura-ai/caura/issues/1419)) ([a69ba38](https://github.com/caura-ai/caura/commit/a69ba3880bc4e4bbc4d6861329d382e6e1bfdb7f))
* **search:** ENTITY_LOOKUP silently drops temporal hints — decline the short-circuit when one is present ([#1422](https://github.com/caura-ai/caura/issues/1422)) ([629daba](https://github.com/caura-ai/caura/commit/629daba9c04508e66ec3645802db06a70a23eb2c))
* **search:** honor search.graph_retrieval on the ENTITY_LOOKUP short-circuit ([#1427](https://github.com/caura-ai/caura/issues/1427)) ([0bf240b](https://github.com/caura-ai/caura/commit/0bf240bff80a3ddd056c635063941bf474dd7a9d))
* **worker:** stop discarding atomic facts on the async enrichment path (A70 step 1) ([#1424](https://github.com/caura-ai/caura/issues/1424)) ([1171c13](https://github.com/caura-ai/caura/commit/1171c1300087ecde31b2c04dd6b2b1263498e07b))


### Documentation

* **settings:** pin and document the reset shape and propagation contract (D17) ([#1421](https://github.com/caura-ai/caura/issues/1421)) ([8198260](https://github.com/caura-ai/caura/commit/8198260e9ac8fc62e1be8327d24878663ac00097))


### Code Refactoring

* **memory:** lift the atomic-fact fan-out out of the background task (A70 step 2a) ([#1428](https://github.com/caura-ai/caura/issues/1428)) ([0a65886](https://github.com/caura-ai/caura/commit/0a658863e9008a7c13c9a44ff80ce94e371b0de9))

## [3.4.1](https://github.com/caura-ai/caura/compare/backend-v3.4.0...backend-v3.4.1) (2026-09-09)


### Code Refactoring

* **doc-search:** give the document top_k cap one source of truth ([#1413](https://github.com/caura-ai/caura/issues/1413)) ([339f3be](https://github.com/caura-ai/caura/commit/339f3bebbdc5656ed81dfa94ea9792868540df1c))

## [3.4.0](https://github.com/caura-ai/caura/compare/backend-v3.3.1...backend-v3.4.0) (2026-09-09)


### Features

* **search:** opt-in strict fleet scoping (C27) ([#1410](https://github.com/caura-ai/caura/issues/1410)) ([5783f8f](https://github.com/caura-ai/caura/commit/5783f8f3f07603c30c9a794ba807f7648491c7e7))
* **search:** raise the top_k ceiling to 200 and give it one source of truth ([#1411](https://github.com/caura-ai/caura/issues/1411)) ([1d86102](https://github.com/caura-ai/caura/commit/1d86102e3ca70bb04c8a05fd61e26f35addf0296))

## [3.3.1](https://github.com/caura-ai/caura/compare/backend-v3.3.0...backend-v3.3.1) (2026-09-08)


### Bug Fixes

* **extraction:** make a degraded extraction visible, and stop one absent field causing it (A69) ([#1397](https://github.com/caura-ai/caura/issues/1397)) ([2903c07](https://github.com/caura-ai/caura/commit/2903c07d00fd73d080e1b016288de120a22430cf))


### Code Refactoring

* **routes:** pass the write identity down instead of re-reading a nullable field ([#1396](https://github.com/caura-ai/caura/issues/1396)) ([a776c6d](https://github.com/caura-ai/caura/commit/a776c6d8f300ae8fee246df10466158fd3e94d86))

## [3.3.0](https://github.com/caura-ai/caura/compare/backend-v3.2.1...backend-v3.3.0) (2026-09-08)


### Features

* **auth:** give the caller identity its own type so stored data can't become one ([#1395](https://github.com/caura-ai/caura/issues/1395)) ([d8b5cf7](https://github.com/caura-ai/caura/commit/d8b5cf7cfa7f570a0300564a92e8e701af464159))


### Bug Fixes

* **extraction:** keep bracketed qualifiers in canonical_name (A67) ([#1392](https://github.com/caura-ai/caura/issues/1392)) ([eb84cf4](https://github.com/caura-ai/caura/commit/eb84cf4b6dd3a2885f07d0d4b5213f92ea857661))

## [3.2.1](https://github.com/caura-ai/caura/compare/backend-v3.2.0...backend-v3.2.1) (2026-09-08)


### Bug Fixes

* **routes:** type-check routes.memories and drop it from the ignore_errors list ([#1387](https://github.com/caura-ai/caura/issues/1387)) ([1d2120b](https://github.com/caura-ai/caura/commit/1d2120b905d25a045232b241399b2d3e0cd0d7da))

## [3.2.0](https://github.com/caura-ai/caura/compare/backend-v3.1.1...backend-v3.2.0) (2026-09-08)


### Features

* **clients:** claim the unscoped npm aliases for the client ([#1386](https://github.com/caura-ai/caura/issues/1386)) ([b2eb816](https://github.com/caura-ai/caura/commit/b2eb8164a1134ae49f23ff35501bd95c11845445))
* **conflicts:** human review of detected conflicts — backend (D11) ([#1389](https://github.com/caura-ai/caura/issues/1389)) ([c598a39](https://github.com/caura-ai/caura/commit/c598a3945d3e45c88fe633a01c996dd83b6fe754))
* **scripts:** add ref-only legacy-name census ([#1382](https://github.com/caura-ai/caura/issues/1382)) ([8b634a9](https://github.com/caura-ai/caura/commit/8b634a96cd00ca3dfcb7fbe749d3861917de4e9d))


### Bug Fixes

* **mcp:** annotate the return type the handlers have actually had since [#147](https://github.com/caura-ai/caura/issues/147) ([#1383](https://github.com/caura-ai/caura/issues/1383)) ([244050d](https://github.com/caura-ai/caura/commit/244050d507bbc761e21d58426b5e03bb4e85b66e))
* **mcp:** type-check mcp_server and drop it from the ignore_errors list ([#1384](https://github.com/caura-ai/caura/issues/1384)) ([822f73d](https://github.com/caura-ai/caura/commit/822f73dccb9d9eec5910a0d2f16735b5f6ef27a6))
* **plugin:** make a missing op branch a build error, and pin every op's route ([#1379](https://github.com/caura-ai/caura/issues/1379)) ([fbf68d0](https://github.com/caura-ai/caura/commit/fbf68d0dfdba7bc3337b04f0c25e012ddf55d3b6))
* **plugin:** stop an unrecognised op falling through to a write ([#1376](https://github.com/caura-ai/caura/issues/1376)) ([23a9895](https://github.com/caura-ai/caura/commit/23a98953b71575c4744c1991c09ee03975c594f1))


### Performance

* **tools:** stop buying five op roll-calls twice in tools/list ([#1381](https://github.com/caura-ai/caura/issues/1381)) ([05f39e8](https://github.com/caura-ai/caura/commit/05f39e8a4d2812b7ea00ac1ac1b6089187d4187f))

## [3.1.1](https://github.com/caura-ai/caura/compare/backend-v3.1.0...backend-v3.1.1) (2026-09-08)


### Bug Fixes

* **tools:** declare the two caura_manage ops the manifest already advertised ([#1373](https://github.com/caura-ai/caura/issues/1373)) ([c14b812](https://github.com/caura-ai/caura/commit/c14b81267961e4af70d12d783f641ba4e4bc2323))

## [3.1.0](https://github.com/caura-ai/caura/compare/backend-v3.0.4...backend-v3.1.0) (2026-09-08)


### Features

* **events:** flip the org family's publishers to the caura twin ([#1372](https://github.com/caura-ai/caura/issues/1372)) ([5457776](https://github.com/caura-ai/caura/commit/5457776023d4b5ef737c50ad5296095b97c82655))

## [3.0.4](https://github.com/caura-ai/caura/compare/backend-v3.0.3...backend-v3.0.4) (2026-09-07)


### Bug Fixes

* **auth:** name the identity-precedence policy so the self-plane rule works ([#1369](https://github.com/caura-ai/caura/issues/1369)) ([57bf64b](https://github.com/caura-ai/caura/commit/57bf64b366b1d6bd7e8022c6a16d37bc75a8823b))


### Documentation

* **tools:** correct four stale claims, and share the route walk they hid behind ([#1371](https://github.com/caura-ai/caura/issues/1371)) ([df099f4](https://github.com/caura-ai/caura/commit/df099f42dd6a9a5261d77f43a34024cf8f16abc8))

## [3.0.3](https://github.com/caura-ai/caura/compare/backend-v3.0.2...backend-v3.0.3) (2026-09-07)


### Bug Fixes

* **auth:** give the self plane its own error code, and make its docstring true ([#1365](https://github.com/caura-ai/caura/issues/1365)) ([cf96569](https://github.com/caura-ai/caura/commit/cf96569e3f158f28119c2be60672fb57702937a1))
* **entities:** block a merge when two bracketed qualifiers conflict (A42) ([#1366](https://github.com/caura-ai/caura/issues/1366)) ([d301525](https://github.com/caura-ai/caura/commit/d3015254be04121fb475ac95b850c00a4e734a05))
* **storage:** lock parent memories in one order, and correct the deadlock note ([#1362](https://github.com/caura-ai/caura/issues/1362)) ([fc09833](https://github.com/caura-ai/caura/commit/fc09833204b4840b39f1b3faf93df8b6572ec30c))


### Documentation

* **observability:** the query contract for contradiction quality (D4) ([#1359](https://github.com/caura-ai/caura/issues/1359)) ([9711fac](https://github.com/caura-ai/caura/commit/9711facd28efa8b1f9dcb21f01781c5425a70523))


### Code Refactoring

* **auth:** give the self plane one gate instead of eight hand-written ifs ([#1364](https://github.com/caura-ai/caura/issues/1364)) ([98ed5f8](https://github.com/caura-ai/caura/commit/98ed5f8094adb5a9d71356679494ff730f8afd79))

## [3.0.2](https://github.com/caura-ai/caura/compare/backend-v3.0.1...backend-v3.0.2) (2026-09-07)


### Bug Fixes

* **embedding:** make the local provider's model configurable and refuse a width mismatch (C38) ([#1342](https://github.com/caura-ai/caura/issues/1342)) ([888292e](https://github.com/caura-ai/caura/commit/888292e370cb699cfe5b8d71f44b478f731fed9e))
* **mcp:** gate caura_insights on write scope ([#1361](https://github.com/caura-ai/caura/issues/1361)) ([aecd1a2](https://github.com/caura-ai/caura/commit/aecd1a2527afa320ed01250e5e68509cec665cf2))

## [3.0.1](https://github.com/caura-ai/caura/compare/backend-v3.0.0...backend-v3.0.1) (2026-09-07)


### Code Refactoring

* **core-api:** name the write entry point for what it does ([#1349](https://github.com/caura-ai/caura/issues/1349)) ([668effe](https://github.com/caura-ai/caura/commit/668effe28dc049a7cad24f45e8c5726c4aacda82))

## [3.0.0](https://github.com/caura-ai/caura/compare/backend-v2.48.11...backend-v3.0.0) (2026-09-07)


### ⚠ BREAKING CHANGES

* **core-api:** delete the legacy write path ([#1347](https://github.com/caura-ai/caura/issues/1347))

### Code Refactoring

* **core-api:** delete the legacy write path ([#1347](https://github.com/caura-ai/caura/issues/1347)) ([f79e52e](https://github.com/caura-ai/caura/commit/f79e52e0c8eb043282fa2a0a05652b9744f5bdbe))

## [2.48.11](https://github.com/caura-ai/caura/compare/backend-v2.48.10...backend-v2.48.11) (2026-09-07)


### Bug Fixes

* **skills-inbox:** add the missing write gate on the five inbox actions ([#1343](https://github.com/caura-ai/caura/issues/1343)) ([3239f84](https://github.com/caura-ai/caura/commit/3239f84292eba2dd6f5b5e7bcff41da3f6c3a828))
* **storage:** insert entity links in one global lock order ([#1346](https://github.com/caura-ai/caura/issues/1346)) ([d7f4cb7](https://github.com/caura-ai/caura/commit/d7f4cb701d7303e354dc6cdec8dc405d52910e8c))
* **tests:** stop test_pipeline_equivalence leaking the legacy write path ([#1345](https://github.com/caura-ai/caura/issues/1345)) ([887c67a](https://github.com/caura-ai/caura/commit/887c67a912f77d781e53eacbff2c09babf904db7))

## [2.48.10](https://github.com/caura-ai/caura/compare/backend-v2.48.9...backend-v2.48.10) (2026-09-07)


### Dependencies

* update alembic requirement from &lt;2,&gt;=1.14 to &gt;=1.19.1,&lt;2 ([#1331](https://github.com/caura-ai/caura/issues/1331)) ([ce008da](https://github.com/caura-ai/caura/commit/ce008daaa6cd010ebb9e4710c815464b61f6cd06))
* update cachetools requirement from &gt;=7.1.7 to &gt;=7.1.8 ([#1332](https://github.com/caura-ai/caura/issues/1332)) ([06e1744](https://github.com/caura-ai/caura/commit/06e1744a025d8f36d0a74da433c8b8a97cf0d387))
* update python-jose requirement from &gt;=3.3 to &gt;=3.5.0 ([#1330](https://github.com/caura-ai/caura/issues/1330)) ([be76b1e](https://github.com/caura-ai/caura/commit/be76b1e61c4d17ae8f98aca16ce03f4c2636d994))

## [2.48.9](https://github.com/caura-ai/caura/compare/backend-v2.48.8...backend-v2.48.9) (2026-09-07)


### Bug Fixes

* **agents:** add the missing write gate on PATCH /agents/{id}/tune ([#1337](https://github.com/caura-ai/caura/issues/1337)) ([d055f6a](https://github.com/caura-ai/caura/commit/d055f6aa8ceb99b0f70c048ec38b6abfc437c37b))
* **fleet:** refuse an agent-scoped credential at POST /fleet/commands ([#1335](https://github.com/caura-ai/caura/issues/1335)) ([685a31f](https://github.com/caura-ai/caura/commit/685a31f264c154b666f91f69f050d54f9fe305c8))

## [2.48.8](https://github.com/caura-ai/caura/compare/backend-v2.48.7...backend-v2.48.8) (2026-09-07)


### Dependencies

* **plugin:** bump @types/node from 26.4.0 to 26.4.1 in /plugin in the npm-minor-patch group ([#1327](https://github.com/caura-ai/caura/issues/1327)) ([93d9974](https://github.com/caura-ai/caura/commit/93d9974fb60d9a9168252443ee31dc321a8f0d02))
* update google-genai requirement from &gt;=2.17.0 to &gt;=2.22.0 ([#1329](https://github.com/caura-ai/caura/issues/1329)) ([ba6150a](https://github.com/caura-ai/caura/commit/ba6150a6ff459ac6cf41d1b3a9d79398d825d67b))
* update pyotp requirement from &gt;=2.9 to &gt;=2.10.0 ([#1328](https://github.com/caura-ai/caura/issues/1328)) ([8ddeb95](https://github.com/caura-ai/caura/commit/8ddeb956c37ac31eb4fd0dfecdeeb839bbcb898c))

## [2.48.7](https://github.com/caura-ai/caura/compare/backend-v2.48.6...backend-v2.48.7) (2026-09-07)


### Bug Fixes

* **reports:** stop leaking the caller's own private rows into group reports ([#1325](https://github.com/caura-ai/caura/issues/1325)) ([1217bd6](https://github.com/caura-ai/caura/commit/1217bd6f86bbcffc148184c48b23f9e7c2e427a1))


### Dependencies

* **actions:** bump docker/setup-qemu-action from 4.2.0 to 4.3.0 in the actions group ([#1333](https://github.com/caura-ai/caura/issues/1333)) ([8b33bc1](https://github.com/caura-ai/caura/commit/8b33bc1ae1ce2f79f98183f9fc750aba6e6b4f71))

## [2.48.6](https://github.com/caura-ai/caura/compare/backend-v2.48.5...backend-v2.48.6) (2026-09-06)


### Bug Fixes

* **memory:** reserve the platform-written keys C25 left forgeable ([#1324](https://github.com/caura-ai/caura/issues/1324)) ([74ba88e](https://github.com/caura-ai/caura/commit/74ba88ea0f3d607357496dced50b5e6e59be2d6c))
* **memory:** sanitize caller metadata on the bulk and update write paths ([#1322](https://github.com/caura-ai/caura/issues/1322)) ([882367c](https://github.com/caura-ai/caura/commit/882367c131bca8d69f78923bd83fd87c0857bcf8))

## [2.48.5](https://github.com/caura-ai/caura/compare/backend-v2.48.4...backend-v2.48.5) (2026-09-06)


### Bug Fixes

* **extraction:** define what "subject" means, so updates can supersede (A66) ([#1317](https://github.com/caura-ai/caura/issues/1317)) ([a1e278e](https://github.com/caura-ai/caura/commit/a1e278e31318a586ac1c487efd449755181557ed))
* **fleet:** block agent-scoped keys from DELETE /fleet/{fleet_id} ([#1321](https://github.com/caura-ai/caura/issues/1321)) ([7f4a1a5](https://github.com/caura-ai/caura/commit/7f4a1a5f1e2e58b300af3963b4fbdbf3d1b95f13))
* **llm:** unwrap singleton JSON arrays instead of discarding valid answers ([#1320](https://github.com/caura-ai/caura/issues/1320)) ([c8c35bd](https://github.com/caura-ai/caura/commit/c8c35bda493817882207b255e02198e2b2752445))

## [2.48.4](https://github.com/caura-ai/caura/compare/backend-v2.48.3...backend-v2.48.4) (2026-09-06)


### Bug Fixes

* **storage:** scope a relation's ENDPOINTS to the tenant, not just the edge ([#1314](https://github.com/caura-ai/caura/issues/1314)) ([3e1fe1b](https://github.com/caura-ai/caura/commit/3e1fe1b9b22484b9ee2bd9a59e511ccf2ed1b5f3))

## [2.48.3](https://github.com/caura-ai/caura/compare/backend-v2.48.2...backend-v2.48.3) (2026-09-06)


### Bug Fixes

* **crystallizer:** stop the dedup sweep re-clustering rows it archived itself ([#1313](https://github.com/caura-ai/caura/issues/1313)) ([ef2f58d](https://github.com/caura-ai/caura/commit/ef2f58dec643ac2719465eb257fd31f0d5962972))
* **governance:** remove the entity rows mined out of a dropped memory ([#1297](https://github.com/caura-ai/caura/issues/1297)) ([89223d3](https://github.com/caura-ai/caura/commit/89223d34b4d2e363db575a022e44219195987ab8))

## [2.48.2](https://github.com/caura-ai/caura/compare/backend-v2.48.1...backend-v2.48.2) (2026-09-05)


### Bug Fixes

* **events:** contract the memory enum so dual_subscribe=False works again ([#1307](https://github.com/caura-ai/caura/issues/1307)) ([2cfdd45](https://github.com/caura-ai/caura/commit/2cfdd45df86b9491d15eb3f50821327a5b27a14c))

## [2.48.1](https://github.com/caura-ai/caura/compare/backend-v2.48.0...backend-v2.48.1) (2026-09-05)


### Bug Fixes

* **events:** stop the malformed-message drop leaking its payload ([#1305](https://github.com/caura-ai/caura/issues/1305)) ([e1faa9c](https://github.com/caura-ai/caura/commit/e1faa9c01a498e5683a6b642f86e80a0666d03a0))
* **startup:** reject blank and whitespace-padded production secrets ([#1308](https://github.com/caura-ai/caura/issues/1308)) ([5ba6460](https://github.com/caura-ai/caura/commit/5ba64609fd992e49e7bd93c4c8b5f3b513b4a370))

## [2.48.0](https://github.com/caura-ai/caura/compare/backend-v2.47.5...backend-v2.48.0) (2026-09-05)


### Features

* **mcp:** refuse an over-plan write, behind a flag ([#1296](https://github.com/caura-ai/caura/issues/1296)) ([4d81241](https://github.com/caura-ai/caura/commit/4d812419459bcf42e582dffe552be8da554f00fc))
* **ops:** alert on embeddings written without provenance ([#1294](https://github.com/caura-ai/caura/issues/1294)) ([491dd15](https://github.com/caura-ai/caura/commit/491dd152b62de61544d1feac065e89d25afab431))
* **storage:** add a repair sweep for un-provenanced embeddings ([#1298](https://github.com/caura-ai/caura/issues/1298)) ([76def6a](https://github.com/caura-ai/caura/commit/76def6a11cdd48cea8302c971815163bf0117dac))


### Bug Fixes

* **client-python:** raise health check HTTP errors ([#1027](https://github.com/caura-ai/caura/issues/1027)) ([831920c](https://github.com/caura-ai/caura/commit/831920c3cd0857940ce985fdad18831f94aa2dac))
* **docs:** remove stale MCP tool count ([#571](https://github.com/caura-ai/caura/issues/571)) ([e32d4ad](https://github.com/caura-ai/caura/commit/e32d4ad6c9efc6956bd6442bd2b30936f6f9e3b8))
* **governance:** cascade a drop or keep_private to rows derived before the verdict ([#1292](https://github.com/caura-ai/caura/issues/1292)) ([f453002](https://github.com/caura-ai/caura/commit/f453002fc6766385c9da8ebc7f80b0154f66624b))
* **health:** give the storage probe a budget bigger than one connect ([#1303](https://github.com/caura-ai/caura/issues/1303)) ([e52c2a2](https://github.com/caura-ai/caura/commit/e52c2a2c1f5cef75addb5eece621ae3fc20075f5))


### Documentation

* **env:** add JWT_SECRET and SETTINGS_ENCRYPTION_KEY to .env.example ([#1299](https://github.com/caura-ai/caura/issues/1299)) ([390f857](https://github.com/caura-ai/caura/commit/390f8573b2769e9767a33aff56005305903bc0b6))

## [2.47.5](https://github.com/caura-ai/caura/compare/backend-v2.47.4...backend-v2.47.5) (2026-09-04)


### Documentation

* **core-api:** finish correcting the stale MCP plan-limit claims ([#1290](https://github.com/caura-ai/caura/issues/1290)) ([a1b0a4c](https://github.com/caura-ai/caura/commit/a1b0a4c74b165e4cac6690a1c57590523e1d6d80))

## [2.47.4](https://github.com/caura-ai/caura/compare/backend-v2.47.3...backend-v2.47.4) (2026-09-04)


### Bug Fixes

* **storage:** record provenance in the embedding backfill ([#1289](https://github.com/caura-ai/caura/issues/1289)) ([37cf8ab](https://github.com/caura-ai/caura/commit/37cf8ab86a39e9c36b302c637e422a4b52d3ab4e))

## [2.47.3](https://github.com/caura-ai/caura/compare/backend-v2.47.2...backend-v2.47.3) (2026-09-04)


### Bug Fixes

* **clients:** retire the MemClaw/MemClawError/MemClawAPIError class aliases ([#1284](https://github.com/caura-ai/caura/issues/1284)) ([c96a6b8](https://github.com/caura-ai/caura/commit/c96a6b8e5986f189f22af73a34a0380f143648f9))
* **ingest:** batch a commit larger than one bulk request instead of 500ing ([#1286](https://github.com/caura-ai/caura/issues/1286)) ([58ddd72](https://github.com/caura-ai/caura/commit/58ddd72cf249d76092a4305906242fdd5a344edc))
* **storage:** refuse a negative tenant usage counter ([#1285](https://github.com/caura-ai/caura/issues/1285)) ([8355f66](https://github.com/caura-ai/caura/commit/8355f66efb456b0cbf6a227b2baf45b449fd75f3))


### Documentation

* **core-api:** correct the stale claim that MCP cannot see plan-limit mode ([#1288](https://github.com/caura-ai/caura/issues/1288)) ([1a07324](https://github.com/caura-ai/caura/commit/1a0732471dba74902d64a18cb54dd16907c09aa9))

## [2.47.2](https://github.com/caura-ai/caura/compare/backend-v2.47.1...backend-v2.47.2) (2026-09-04)


### Bug Fixes

* **autochunk:** degrade a failed child embed instead of 500ing a persisted write ([#1278](https://github.com/caura-ai/caura/issues/1278)) ([2342f86](https://github.com/caura-ai/caura/commit/2342f869f0f358da4ac1ea4f542e463db1f67037))
* **bulk:** key per-item idempotency on content, not on position ([#1283](https://github.com/caura-ai/caura/issues/1283)) ([fa779e5](https://github.com/caura-ai/caura/commit/fa779e59174639ff2dfab73c28aa112a5d53a217))
* **core-api:** stamp provenance on bulk re-embed fallbacks ([#1281](https://github.com/caura-ai/caura/issues/1281)) ([46eb44a](https://github.com/caura-ai/caura/commit/46eb44abe2cd376d89d57b5973313bfe104f1235))

## [2.47.1](https://github.com/caura-ai/caura/compare/backend-v2.47.0...backend-v2.47.1) (2026-09-04)


### Bug Fixes

* **fleet:** gate the heartbeat behind enforce_read_only ([#1272](https://github.com/caura-ai/caura/issues/1272)) ([352a4bc](https://github.com/caura-ai/caura/commit/352a4bc65cd438cd934cb14f635a60cf58dde8a2))
* **graph:** apply the evidence-visibility filter on GET /graph ([#1273](https://github.com/caura-ai/caura/issues/1273)) ([04ad172](https://github.com/caura-ai/caura/commit/04ad1720077fed36e0f72a1d07672fc07f4b6123))
* **ratchet:** resolve the permanent-red completion case, add the central workflow ([#1275](https://github.com/caura-ai/caura/issues/1275)) ([fb64377](https://github.com/caura-ai/caura/commit/fb64377f3b27a3e6b79e339eb3a51ab3889a934a))
* **skills:** gate the STORED status, not just the written one ([#1269](https://github.com/caura-ai/caura/issues/1269)) ([b0a576a](https://github.com/caura-ai/caura/commit/b0a576a51586fd1e2d0f44e3d22991cd2f089a8b))
* **storage:** give a bulk batch one column list ([#1274](https://github.com/caura-ai/caura/issues/1274)) ([7c94e1d](https://github.com/caura-ai/caura/commit/7c94e1dbe46716038f2dc47449a38162b38dd58c))


### Documentation

* **ratchet:** note that release_please_changelogs is now inert ([#1270](https://github.com/caura-ai/caura/issues/1270)) ([f1d7b90](https://github.com/caura-ai/caura/commit/f1d7b909085865f14c0737b15b933196bf478536))
* **ruff:** correct do_not_touch_sentinel.py's false byte-identity claim ([#1279](https://github.com/caura-ai/caura/issues/1279)) ([b186759](https://github.com/caura-ai/caura/commit/b18675965977aa376b054d090f5dcc6005539e70))

## [2.47.0](https://github.com/caura-ai/caura/compare/backend-v2.46.2...backend-v2.47.0) (2026-09-04)


### Features

* dual-path serve the bundled and standalone skills under caura alongside memclaw ([#1261](https://github.com/caura-ai/caura/issues/1261)) ([43cb230](https://github.com/caura-ai/caura/commit/43cb230ae9f897d2f0009e68d7fc54fdd1c62f9e))
* dual-read alias the six gateway RPC commands from memclaw.* to caura.* ([#1263](https://github.com/caura-ai/caura/issues/1263)) ([a087c7a](https://github.com/caura-ai/caura/commit/a087c7a2ee9017e384b454b13c82e20e58769f73))
* **whoami:** report trust_level so callers stop probing to find out ([#1260](https://github.com/caura-ai/caura/issues/1260)) ([b87e1ea](https://github.com/caura-ai/caura/commit/b87e1ea1ecae7e5d117fe1795c218dec0303004b))


### Bug Fixes

* **mcp:** enforce CAURA_API_KEY on /mcp before the header-trust path ([#1266](https://github.com/caura-ai/caura/issues/1266)) ([eb69f46](https://github.com/caura-ai/caura/commit/eb69f46a6f6b9cf2d93f8ffa528e2d6de5d550a3))
* **ratchet:** exclude CHANGELOG.md from the gate unconditionally ([#1265](https://github.com/caura-ai/caura/issues/1265)) ([b83038d](https://github.com/caura-ai/caura/commit/b83038d74a146d2305f7181b8699491c55c916ad))
* **recall:** resolve the read identity by the same rule as /search ([#1268](https://github.com/caura-ai/caura/issues/1268)) ([873eb6b](https://github.com/caura-ai/caura/commit/873eb6b4d9135afd948ca9abc1744f4c3ca59d3a))
* **search:** gate every requested fleet, not just the single-fleet case ([#1267](https://github.com/caura-ai/caura/issues/1267)) ([10db245](https://github.com/caura-ai/caura/commit/10db245874c004514b2a90a68ec9aadf7316b866))


### Documentation

* **skills:** stop telling agents to discover permissions by attempting the operation ([#1264](https://github.com/caura-ai/caura/issues/1264)) ([4693c42](https://github.com/caura-ai/caura/commit/4693c42695f36e7ecf26c8eab3ce1473fbdc59d6))

## [2.46.2](https://github.com/caura-ai/caura/compare/backend-v2.46.1...backend-v2.46.2) (2026-09-03)


### Bug Fixes

* **auth:** scope the delete trust gate to agent credentials ([#1259](https://github.com/caura-ai/caura/issues/1259)) ([e21b383](https://github.com/caura-ai/caura/commit/e21b383b4faa1af551006bda48bb2db0334f622d))
* **clients:** retire the memclaw-interviewer console script ([#1245](https://github.com/caura-ai/caura/issues/1245)) ([70950a1](https://github.com/caura-ai/caura/commit/70950a1831d826816c701189911eb91be42b7c2d))
* **plugin:** rename the systemd TLS drop-in from memclaw-tls.conf to caura-tls.conf ([#1247](https://github.com/caura-ai/caura/issues/1247)) ([c093048](https://github.com/caura-ai/caura/commit/c0930483b89f8431bc2fe9c60d3b23906367a421))


### Documentation

* drop the MemClaw trademark assertion from NOTICE and README ([#1258](https://github.com/caura-ai/caura/issues/1258)) ([74521e1](https://github.com/caura-ai/caura/commit/74521e17500d21a68f3994b2856e7013a1b1d7cf))
* floor-mark two more memclaw mentions in the integration guide ([#1254](https://github.com/caura-ai/caura/issues/1254)) ([113e4ba](https://github.com/caura-ai/caura/commit/113e4ba4284e3d9b6d592a3d9a755398645d3eb1))

## [2.46.1](https://github.com/caura-ai/caura/compare/backend-v2.46.0...backend-v2.46.1) (2026-09-03)


### Bug Fixes

* **clients:** delete the legacy memclaw client packages and workflow ([#1244](https://github.com/caura-ai/caura/issues/1244)) ([caa1c3e](https://github.com/caura-ai/caura/commit/caa1c3e81a1b23334718cf3a120d34e554b4158d))

## [2.46.0](https://github.com/caura-ai/caura/compare/backend-v2.45.0...backend-v2.46.0) (2026-09-02)


### Features

* **gate:** a third marker for deferred work that stays counted ([#1234](https://github.com/caura-ai/caura/issues/1234)) ([bb90c09](https://github.com/caura-ai/caura/commit/bb90c0936d1442b1217a6040367180114cf5d4de))
* **storage:** accept a binding tenant_id on the usage query (expand step) ([#1235](https://github.com/caura-ai/caura/issues/1235)) ([d30e311](https://github.com/caura-ai/caura/commit/d30e31186882d176abc246e445a9c3e4bf415e0a))


### Bug Fixes

* **contradiction:** stop candidate queries reaching into another agent's private memories (A54, D3) ([#1237](https://github.com/caura-ai/caura/issues/1237)) ([cf33cb5](https://github.com/caura-ai/caura/commit/cf33cb58235a9bd539e5bf0f9d62990dd68e881a))
* **gate:** stop a floor-to-deferred transition charging an unrelated move ([#1238](https://github.com/caura-ai/caura/issues/1238)) ([4d3a03d](https://github.com/caura-ai/caura/commit/4d3a03dfa77498225aaa1b2139b343a4c52d49ee))
* **storage:** require a binding tenant on the usage query (contract step) ([#1236](https://github.com/caura-ai/caura/issues/1236)) ([98d515a](https://github.com/caura-ai/caura/commit/98d515ac14d0438c9a8f1f720040eac329d1be01))


### Documentation

* **outcome-inference:** correct the recall-log gap and pin the Phase 2 tenant predicate ([#1232](https://github.com/caura-ai/caura/issues/1232)) ([c07013c](https://github.com/caura-ai/caura/commit/c07013c3e966a87112ca9adb9c7fac17bcc66cc2))
* **outcome-inference:** stop naming a table that was never built ([#1241](https://github.com/caura-ai/caura/issues/1241)) ([e084ff6](https://github.com/caura-ai/caura/commit/e084ff61907619afa05c941ab19c84d0bfd6a283))

## [2.45.0](https://github.com/caura-ai/caura/compare/backend-v2.44.0...backend-v2.45.0) (2026-09-01)


### Features

* **llm:** migrate VertexLLMProvider to google-genai, unlock Gemini 3.x ([#1209](https://github.com/caura-ai/caura/issues/1209)) ([47b9226](https://github.com/caura-ai/caura/commit/47b922614de5b5f69dedd1bd34f52c796c1921d9))
* **mcp:** bill the batch write against the write counter, flag-gated ([#1225](https://github.com/caura-ai/caura/issues/1225)) ([779c480](https://github.com/caura-ai/caura/commit/779c48041c52163fd481edf5c77fd1910cbc9324))


### Bug Fixes

* **search:** stop withholding information the caller needs (A28, C6, D6) ([#1228](https://github.com/caura-ai/caura/issues/1228)) ([cd93712](https://github.com/caura-ai/caura/commit/cd937126ef556f63936a8d21aae569a321a1c78d))


### Performance

* **llm:** warm the Vertex genai client at startup, not in the first request ([#1230](https://github.com/caura-ai/caura/issues/1230)) ([cb4bbb5](https://github.com/caura-ai/caura/commit/cb4bbb5d78de82f5905d44a660c6f16408d52c50))


### Documentation

* **gate:** say what the tenant-scope categories actually assert ([#1229](https://github.com/caura-ai/caura/issues/1229)) ([7ab13d6](https://github.com/caura-ai/caura/commit/7ab13d60833a44f0a4ca12466fc8c878d216b3cd))

## [2.44.0](https://github.com/caura-ai/caura/compare/backend-v2.43.0...backend-v2.44.0) (2026-09-01)


### Features

* **gate:** report the AST half without an installed tree ([#1224](https://github.com/caura-ai/caura/issues/1224)) ([07412b1](https://github.com/caura-ai/caura/commit/07412b10e515d1b2bd20bc27657834d118f0b22b))

## [2.43.0](https://github.com/caura-ai/caura/compare/backend-v2.42.2...backend-v2.43.0) (2026-09-01)


### Features

* **mcp:** report the writes a plan limit would have refused ([#1221](https://github.com/caura-ai/caura/issues/1221)) ([63e5723](https://github.com/caura-ai/caura/commit/63e5723d6821456493c6fb4374c4dc1dd6462252))
* **search:** let a caller assert an identity without filtering to it ([#1222](https://github.com/caura-ai/caura/issues/1222)) ([b63ce8a](https://github.com/caura-ai/caura/commit/b63ce8a5f3f72aeba10e3e19b1f4d391b6ada17a))

## [2.42.2](https://github.com/caura-ai/caura/compare/backend-v2.42.1...backend-v2.42.2) (2026-09-01)


### Bug Fixes

* **api:** enforce the read-only capability gate on memory update ([#1217](https://github.com/caura-ai/caura/issues/1217)) ([1b9e3ce](https://github.com/caura-ai/caura/commit/1b9e3ce6a12a68abe820704d0b8480296b7b572e))
* **api:** stop /whoami claiming a gateway identity it never verified ([#1218](https://github.com/caura-ai/caura/issues/1218)) ([81c9b8d](https://github.com/caura-ai/caura/commit/81c9b8d6640bcd3d0a2bbca207c404c814db57d7))

## [2.42.1](https://github.com/caura-ai/caura/compare/backend-v2.42.0...backend-v2.42.1) (2026-09-01)


### Bug Fixes

* **contradiction:** decouple the judge's provider from entity extraction (C2, A32) ([#1149](https://github.com/caura-ai/caura/issues/1149)) ([272c701](https://github.com/caura-ai/caura/commit/272c70102ba834c3c086b8c076367ed647732a59))
* **storage:** scope the conflict record's memory refs to the owning tenant ([#1215](https://github.com/caura-ai/caura/issues/1215)) ([2fd2816](https://github.com/caura-ai/caura/commit/2fd2816ecd5d5331ec26222a15d9abc0dabb87d5))

## [2.42.0](https://github.com/caura-ai/caura/compare/backend-v2.41.1...backend-v2.42.0) (2026-09-01)


### Features

* **api:** report the credential kind from /whoami ([#1203](https://github.com/caura-ai/caura/issues/1203)) ([826805b](https://github.com/caura-ai/caura/commit/826805b7cc12bfa55f4c395db94dc38d56801ebe))
* **write:** report where a memory's weight came from ([#1207](https://github.com/caura-ai/caura/issues/1207)) ([9034066](https://github.com/caura-ai/caura/commit/9034066e15eb575da95acafcc811ccf19d148e27))


### Bug Fixes

* **release:** keep service lock versions in sync ([#1213](https://github.com/caura-ai/caura/issues/1213)) ([3fe2715](https://github.com/caura-ai/caura/commit/3fe271558dfc00ac2154a898ef2844e46fb5cc29))
* **usage:** let a tenant at its plan limit still transition a memory ([#1196](https://github.com/caura-ai/caura/issues/1196)) ([1630255](https://github.com/caura-ai/caura/commit/1630255037acf573b71a94d8534ce3fac2d6405a))


### Documentation

* **mcp:** tell integrators to size tool timeouts for caura_insights ([#1201](https://github.com/caura-ai/caura/issues/1201)) ([aef6f4c](https://github.com/caura-ai/caura/commit/aef6f4c0785138f569e7926b0fba58b6db19965f))

## [2.41.1](https://github.com/caura-ai/caura/compare/backend-v2.41.0...backend-v2.41.1) (2026-09-01)


### Bug Fixes

* **storage:** make the insights routes' tenant binding visible to the gate ([#1199](https://github.com/caura-ai/caura/issues/1199)) ([43baa5a](https://github.com/caura-ai/caura/commit/43baa5a22c09ff08d97a1e63eddb0bf7a70b7a0f))

## [2.41.0](https://github.com/caura-ai/caura/compare/backend-v2.40.0...backend-v2.41.0) (2026-09-01)


### Features

* **api:** report whether a search bumped recall_count ([#1189](https://github.com/caura-ai/caura/issues/1189)) ([3327242](https://github.com/caura-ai/caura/commit/3327242110f0096fb5877326dc25b66700066326))
* **mcp:** return objects from caura_manage transition and delete ([#1192](https://github.com/caura-ai/caura/issues/1192)) ([5742a7b](https://github.com/caura-ai/caura/commit/5742a7bd95f82e718470e8f79faa90afd2f04133))


### Bug Fixes

* **ci:** authenticate release-please changelog exemption ([#1194](https://github.com/caura-ai/caura/issues/1194)) ([7482218](https://github.com/caura-ai/caura/commit/7482218ed2ae89f4e0f896cdba1175a5301d794c))


### Documentation

* define alias retirement policy ([#1193](https://github.com/caura-ai/caura/issues/1193)) ([d15973b](https://github.com/caura-ai/caura/commit/d15973be8f70e9ef8b4e9e7ae2203d9721adcf17))

## [2.40.0](https://github.com/caura-ai/caura/compare/backend-v2.39.4...backend-v2.40.0) (2026-09-01)


### Features

* **mcp:** make a capped top_k visible and name list rows items ([#1190](https://github.com/caura-ai/caura/issues/1190)) ([6711083](https://github.com/caura-ai/caura/commit/67110830f82cff0250ed5c586f3fa95ae008659b))

## [2.39.4](https://github.com/caura-ai/caura/compare/backend-v2.39.3...backend-v2.39.4) (2026-09-01)


### Dependencies

* update slowapi requirement from &lt;1.0,&gt;=0.1.9 to &gt;=0.1.10,&lt;1.0 ([#918](https://github.com/caura-ai/caura/issues/918)) ([fd00918](https://github.com/caura-ai/caura/commit/fd009185fde922ea6a5ae69bb13b8f9693cfe7ea))

## [2.39.3](https://github.com/caura-ai/caura/compare/backend-v2.39.2...backend-v2.39.3) (2026-09-01)


### Documentation

* **plugin:** name the edge-auth condition, not a host ([#1185](https://github.com/caura-ai/caura/issues/1185)) ([8b05817](https://github.com/caura-ai/caura/commit/8b05817d3f2c7122644f8f07b64a5d97ec4702c7))

## [2.39.2](https://github.com/caura-ai/caura/compare/backend-v2.39.1...backend-v2.39.2) (2026-09-01)


### Dependencies

* **actions:** bump the actions group with 2 updates ([#1135](https://github.com/caura-ai/caura/issues/1135)) ([47ec5ca](https://github.com/caura-ai/caura/commit/47ec5ca2fdc84a87c4e9aba3e2528ee83697b130))
* update mcp requirement from &lt;2,&gt;=1.28.1 to &gt;=2.1.1,&lt;3 ([#1134](https://github.com/caura-ai/caura/issues/1134)) ([9f9f25b](https://github.com/caura-ai/caura/commit/9f9f25be00c98442b881eb04418efe43bab171d1))
* update pydantic-settings requirement from &lt;3,&gt;=2.0 to &gt;=2.15.0,&lt;3 ([#1133](https://github.com/caura-ai/caura/issues/1133)) ([453a566](https://github.com/caura-ai/caura/commit/453a566b3810b79a309cbb38e0eb42f5fb264631))

## [2.39.1](https://github.com/caura-ai/caura/compare/backend-v2.39.0...backend-v2.39.1) (2026-09-01)


### Dependencies

* **plugin:** bump @types/node from 26.2.0 to 26.4.0 in /plugin in the npm-minor-patch group across 1 directory ([#1130](https://github.com/caura-ai/caura/issues/1130)) ([f354e6b](https://github.com/caura-ai/caura/commit/f354e6b147f955095f1bffdcc9932000b1515856))

## [2.39.0](https://github.com/caura-ai/caura/compare/backend-v2.38.1...backend-v2.39.0) (2026-08-31)


### Features

* **ratchet:** centralize fleet configuration ([#1172](https://github.com/caura-ai/caura/issues/1172)) ([627db00](https://github.com/caura-ai/caura/commit/627db009cd9145619d29d7aaa7e88dc97ec7c1a5))


### Bug Fixes

* **storage:** scope the report read to the caller's tenant ([#1178](https://github.com/caura-ai/caura/issues/1178)) ([1c35609](https://github.com/caura-ai/caura/commit/1c356090b7371ba93473f20a8465730a828727e0))

## [2.38.1](https://github.com/caura-ai/caura/compare/backend-v2.38.0...backend-v2.38.1) (2026-08-31)


### Bug Fixes

* **events:** contract lifecycle topic names (AD) ([#1176](https://github.com/caura-ai/caura/issues/1176)) ([d001857](https://github.com/caura-ai/caura/commit/d001857aa02bb282a5d4d6e05df8c7bb0675c491))
* **storage:** scope the entity-by-id reads to the caller's tenant ([#1174](https://github.com/caura-ai/caura/issues/1174)) ([a245776](https://github.com/caura-ai/caura/commit/a245776733b8127c95be326a4fe9bddfc9679700))
* **storage:** scope the fleet read paths to the caller's tenant ([#1173](https://github.com/caura-ai/caura/issues/1173)) ([73817f5](https://github.com/caura-ai/caura/commit/73817f544d9b6a516d0496da35402f7d789a97bc))


### Dependencies

* update google-cloud-aiplatform requirement from &lt;2,&gt;=1.80 to &gt;=2.0.1,&lt;3 ([#1131](https://github.com/caura-ai/caura/issues/1131)) ([6e83c48](https://github.com/caura-ai/caura/commit/6e83c482b28458b651686f45325906542f7a1caa))

## [2.38.0](https://github.com/caura-ai/caura/compare/backend-v2.37.3...backend-v2.38.0) (2026-08-31)


### Features

* **gate:** check that a tenant predicate cannot be rewritten by its own request ([#1143](https://github.com/caura-ai/caura/issues/1143)) ([84e4e78](https://github.com/caura-ai/caura/commit/84e4e78bcb5f8dac39982fabba7b5b619a18bef8))


### Bug Fixes

* **gate:** report tenancy allowlist composition ([#1166](https://github.com/caura-ai/caura/issues/1166)) ([06c4546](https://github.com/caura-ai/caura/commit/06c45460423b10812cb7ee9344b0a9e57fe6e6f8))
* **storage:** scope the entity-link reads to the caller's tenant ([#1162](https://github.com/caura-ai/caura/issues/1162)) ([a70115d](https://github.com/caura-ai/caura/commit/a70115d3a4beb264e7cafa6b0688bef4a43b99e6))


### Documentation

* **sunset:** the step after the flip, and the mirror neither gate counts ([#1169](https://github.com/caura-ai/caura/issues/1169)) ([fdab945](https://github.com/caura-ai/caura/commit/fdab94583f0f9e2aab97d7a74ae082d6f083f467))

## [2.37.3](https://github.com/caura-ai/caura/compare/backend-v2.37.2...backend-v2.37.3) (2026-08-31)


### Bug Fixes

* **documents:** refuse an upsert that guts a stored document (C34) ([#1145](https://github.com/caura-ai/caura/issues/1145)) ([68126b9](https://github.com/caura-ai/caura/commit/68126b9ec9a708852dc7bfa7adc451f55498a6bf))
* **memory:** say "add" where the entity-link trail said "replaced" ([#1156](https://github.com/caura-ai/caura/issues/1156)) ([b85027a](https://github.com/caura-ai/caura/commit/b85027aedf28401e1fd92487aa7072345108b516))
* **memory:** surface an entity link storage refused ([#1153](https://github.com/caura-ai/caura/issues/1153)) ([617c482](https://github.com/caura-ai/caura/commit/617c4820ae13b254c0687a05a8739f88ce46e676))
* **storage:** bind entity-link creation to the caller's tenant ([#1152](https://github.com/caura-ai/caura/issues/1152)) ([fd3ac96](https://github.com/caura-ai/caura/commit/fd3ac964c18aa45c6cb72fc0c913876eeefd08da))
* **storage:** bind memory-entity links to the caller's tenant ([#1148](https://github.com/caura-ai/caura/issues/1148)) ([2e64c7a](https://github.com/caura-ai/caura/commit/2e64c7aa48041722e6d72e680a9852e08d08fbf4))
* **storage:** scope dedup review decisions to tenant ([#1154](https://github.com/caura-ai/caura/issues/1154)) ([8b631e7](https://github.com/caura-ai/caura/commit/8b631e792bd3f94f9c97bf97e864fa9607e6319c))
* **storage:** scope lifecycle audit finalization to org ([#1150](https://github.com/caura-ai/caura/issues/1150)) ([94437d1](https://github.com/caura-ai/caura/commit/94437d1f03b0d0b8eaf33c27986cc2cca8477f4b))
* **storage:** scope recall increments to tenant ([#1159](https://github.com/caura-ai/caura/issues/1159)) ([5c1c1bc](https://github.com/caura-ai/caura/commit/5c1c1bc251de1206f29940463138ca4a0103512a)), closes [#1088](https://github.com/caura-ai/caura/issues/1088)
* **storage:** scope report finalization to the owning tenant ([#1160](https://github.com/caura-ai/caura/issues/1160)) ([0dd15c2](https://github.com/caura-ai/caura/commit/0dd15c2cc018b45679d86df3310cd926b4434f09))

## [2.37.2](https://github.com/caura-ai/caura/compare/backend-v2.37.1...backend-v2.37.2) (2026-08-31)


### Bug Fixes

* **agent:** bind search-profile reset to tenant ([#1126](https://github.com/caura-ai/caura/issues/1126)) ([f1c4d02](https://github.com/caura-ai/caura/commit/f1c4d02b6d59088db483e42d967888b39813c035)), closes [#1089](https://github.com/caura-ai/caura/issues/1089)
* **fleet:** keep the primary key out of the node upsert's conflict path ([#1129](https://github.com/caura-ai/caura/issues/1129)) ([3998e2d](https://github.com/caura-ai/caura/commit/3998e2dfa7771970722479ca02d88561b41368d1))
* **fleet:** scope command deletion to tenant ([#1141](https://github.com/caura-ai/caura/issues/1141)) ([f8fc951](https://github.com/caura-ai/caura/commit/f8fc9513c4f541e9099e1625abee02489b4eee4f)), closes [#1090](https://github.com/caura-ai/caura/issues/1090)
* **storage:** scope agent search-profile updates to tenant ([#1144](https://github.com/caura-ai/caura/issues/1144)) ([98b4502](https://github.com/caura-ai/caura/commit/98b4502095487a2f105605f6b3e092ec523c306a)), closes [#1084](https://github.com/caura-ai/caura/issues/1084)


### Documentation

* **plugin:** correct legacy floor classifications ([#1128](https://github.com/caura-ai/caura/issues/1128)) ([51c33d9](https://github.com/caura-ai/caura/commit/51c33d9fceafd78880b214498dcae472ed00ac99))
* **storage:** verify opaque-body tenant bindings ([#1125](https://github.com/caura-ai/caura/issues/1125)) ([24aea6c](https://github.com/caura-ai/caura/commit/24aea6c1f0831ef310ea0cdd884525529ed505c6))
* **sunset:** correct the Terraform floor and the ratchet's copy count ([#1142](https://github.com/caura-ai/caura/issues/1142)) ([9653efc](https://github.com/caura-ai/caura/commit/9653efc43ded1baa7fdaf7217841f3d91c7c1081))
* **sunset:** record lifecycle subscription drain evidence ([#1136](https://github.com/caura-ai/caura/issues/1136)) ([12cc130](https://github.com/caura-ai/caura/commit/12cc13004ba7ad85f8d8cf0d2db09c1a253a57c5))

## [2.37.1](https://github.com/caura-ai/caura/compare/backend-v2.37.0...backend-v2.37.1) (2026-08-30)


### Bug Fixes

* **memory:** keep identity and scope columns out of the by-id patch ([#1122](https://github.com/caura-ai/caura/issues/1122)) ([fc17848](https://github.com/caura-ai/caura/commit/fc178481d4ac67b406ba3eb0109a094f3d8ac3af))

## [2.37.0](https://github.com/caura-ai/caura/compare/backend-v2.36.1...backend-v2.37.0) (2026-08-30)


### Features

* expose lifecycle audit observation for active probes ([#1108](https://github.com/caura-ai/caura/issues/1108)) ([a5a5e49](https://github.com/caura-ai/caura/commit/a5a5e4921657274926a30e0296b9054d428dea54))


### Bug Fixes

* **entity:** scope the single-row update to the caller's tenant ([#1119](https://github.com/caura-ai/caura/issues/1119)) ([f93f4e1](https://github.com/caura-ai/caura/commit/f93f4e187908fa2c59549c3f60b20a0473fd3814))
* **fleet:** scope the command ack to the caller's tenant ([#1111](https://github.com/caura-ai/caura/issues/1111)) ([f6921e1](https://github.com/caura-ai/caura/commit/f6921e19e02bf277a1aa26c64360d79d2fc3585f))
* **memory:** scope the single-row delete to the caller's tenant ([#1115](https://github.com/caura-ai/caura/issues/1115)) ([108453e](https://github.com/caura-ai/caura/commit/108453ec7bd6f1becc7c2a49e5d8203dd04c9164))
* **ratchet:** harden passing change summaries ([#1117](https://github.com/caura-ai/caura/issues/1117)) ([a9688c3](https://github.com/caura-ai/caura/commit/a9688c3b361d144564f8d277af9f67ffbd54c7c0))
* **ratchet:** reconcile moves across commits ([#1116](https://github.com/caura-ai/caura/issues/1116)) ([e397326](https://github.com/caura-ai/caura/commit/e397326668dc53ac815238d6b7fa5a2a84f9004d))
* **ratchet:** separate annotations from removals ([#1105](https://github.com/caura-ai/caura/issues/1105)) ([87a68a1](https://github.com/caura-ai/caura/commit/87a68a12e9046e718d69bdf1c757c157f08d5dfb))


### Dependencies

* update aiosqlite requirement from &lt;1,&gt;=0.19 to &gt;=0.22.1,&lt;1 ([#919](https://github.com/caura-ai/caura/issues/919)) ([fe493dc](https://github.com/caura-ai/caura/commit/fe493dc047a4f4f64ce899e73f79b0c3f2b12fd5))


### Documentation

* **plugin:** correct pre-A1 matcher history ([#1113](https://github.com/caura-ai/caura/issues/1113)) ([a750d35](https://github.com/caura-ai/caura/commit/a750d35ea36cc0eb3d742371925e9bc2ed9561fd))
* **readme:** show cross-agent fleet recall ([#1107](https://github.com/caura-ai/caura/issues/1107)) ([853b020](https://github.com/caura-ai/caura/commit/853b0205835ded06355ce42b68d428e40be70720))
* **rebrand:** record release-please ratchet scope ([#1114](https://github.com/caura-ai/caura/issues/1114)) ([4ed86dc](https://github.com/caura-ai/caura/commit/4ed86dc02a142beec6f37affe4bacbd5fcb477ee))
* **sunset:** record why the lifecycle probes stay separate ([#1120](https://github.com/caura-ai/caura/issues/1120)) ([6742621](https://github.com/caura-ai/caura/commit/6742621e8bc69c1d99ca1eda0fae0ff850592a63))

## [2.36.1](https://github.com/caura-ai/caura/compare/backend-v2.36.0...backend-v2.36.1) (2026-08-30)


### Bug Fixes

* **npm:** enforce client tag and package brand agreement ([#1103](https://github.com/caura-ai/caura/issues/1103)) ([8b323fc](https://github.com/caura-ai/caura/commit/8b323fcf60cda7e5bd839b4bb189e7ad637cb791))
* **usage:** log counters stranded at shutdown ([#1102](https://github.com/caura-ai/caura/issues/1102)) ([83a43d1](https://github.com/caura-ai/caura/commit/83a43d1bb488d44f6e49e291c06992d494c52047))


### Documentation

* **readme:** split reference material ([#1100](https://github.com/caura-ai/caura/issues/1100)) ([72129a4](https://github.com/caura-ai/caura/commit/72129a4ccf2ef2b1b826cd97e94f51c60fc2c239))

## [2.36.0](https://github.com/caura-ai/caura/compare/backend-v2.35.4...backend-v2.36.0) (2026-08-30)


### Features

* **crystallizer:** subject-local Type-II state materializer, shadow phase (A59) ([#1077](https://github.com/caura-ai/caura/issues/1077)) ([3c7998e](https://github.com/caura-ai/caura/commit/3c7998e12af2bd1eb4b6c236916e1d8736ead3de))
* **storage:** gate the tenancy invariant in CI ([#1069](https://github.com/caura-ai/caura/issues/1069)) ([d7bb4ca](https://github.com/caura-ai/caura/commit/d7bb4ca48a1651d642568251969e5a3a54f318c3))


### Bug Fixes

* **contradiction:** lower the candidate floor to 0.45 so paraphrased updates reach the judge (A63) ([#1025](https://github.com/caura-ai/caura/issues/1025)) ([0868e4d](https://github.com/caura-ai/caura/commit/0868e4d625974418f2170edea051964441d05921))
* **crystallizer:** Type-II precision gates — 10% -&gt; 80% on the same corpus (A59) ([#1079](https://github.com/caura-ai/caura/issues/1079)) ([debfb42](https://github.com/caura-ai/caura/commit/debfb42de1c2d34126fdf84663769c0322addbba))
* **search:** preserve lexical matches through candidate limits ([#1092](https://github.com/caura-ai/caura/issues/1092)) ([e92464a](https://github.com/caura-ai/caura/commit/e92464af97cae97b2652b61e9595bf5262041ff3))
* **storage:** require a binding tenant on quality-metrics ([#1101](https://github.com/caura-ai/caura/issues/1101)) ([f9fbb1b](https://github.com/caura-ai/caura/commit/f9fbb1b01a597a4e6499860159aa1b338d013922))


### Documentation

* **readme:** fix the quickstart write, field paths, and single-agent framing ([#1076](https://github.com/caura-ai/caura/issues/1076)) ([455c5dd](https://github.com/caura-ai/caura/commit/455c5dd25595e5ce9dff4419edfb9b46a2036e65))


### Code Refactoring

* **npm:** make @caura/client the implementation ([#1099](https://github.com/caura-ai/caura/issues/1099)) ([01780ea](https://github.com/caura-ai/caura/commit/01780eac72d276b92c42fc20d6fa10b074f2ad5e))

## [2.35.4](https://github.com/caura-ai/caura/compare/backend-v2.35.3...backend-v2.35.4) (2026-08-30)


### Bug Fixes

* **fleet:** require an explicit tenant scope on the command-status update ([#1067](https://github.com/caura-ai/caura/issues/1067)) ([a6f7952](https://github.com/caura-ai/caura/commit/a6f79527cdd02e4f88020f094d9fc6757f00036b))
* **memories:** require a tenant scope on bulk-get, and apply it in SQL ([#1074](https://github.com/caura-ai/caura/issues/1074)) ([a943a44](https://github.com/caura-ai/caura/commit/a943a44058dbc09c67c2639fc113e4e24ee9cacd))
* **memories:** require a tenant scope on GET /memories/{id} ([#1075](https://github.com/caura-ai/caura/issues/1075)) ([812e0cd](https://github.com/caura-ai/caura/commit/812e0cd7181d1e8ce9f09e363c9cce235adc9053))
* **storage:** require shared-secret authentication ([#1066](https://github.com/caura-ai/caura/issues/1066)) ([d6fd10b](https://github.com/caura-ai/caura/commit/d6fd10b920d23ca270e4153dd164cc37989a623e))
* **version:** honor whitespace-empty overrides ([#1065](https://github.com/caura-ai/caura/issues/1065)) ([00abbf3](https://github.com/caura-ai/caura/commit/00abbf305a3c38317cd3fae117158e0955938bb7))


### Dependencies

* update pgvector requirement from &lt;1,&gt;=0.3 to &gt;=0.5.0,&lt;1 ([#921](https://github.com/caura-ai/caura/issues/921)) ([f95ee96](https://github.com/caura-ai/caura/commit/f95ee96710280d773175e09f4fad88fd848f8cdd))
* update sqlalchemy requirement from &lt;3,&gt;=2.0 to &gt;=2.0.52,&lt;3 ([#920](https://github.com/caura-ai/caura/issues/920)) ([784e52b](https://github.com/caura-ai/caura/commit/784e52b33aeaaf374dbaf5a67c6374a883c53251))


### Code Refactoring

* **core:** refresh stale legacy-name prose ([#1063](https://github.com/caura-ai/caura/issues/1063)) ([594e173](https://github.com/caura-ai/caura/commit/594e173fc91ed0da3c6bdee29057a3f5153f8d45))

## [2.35.3](https://github.com/caura-ai/caura/compare/backend-v2.35.2...backend-v2.35.3) (2026-08-29)


### Documentation

* refresh stale legacy-name prose ([#1059](https://github.com/caura-ai/caura/issues/1059)) ([6259b43](https://github.com/caura-ai/caura/commit/6259b43308bbdb6e6549ee3fce3e685dd32f30e5))

## [2.35.2](https://github.com/caura-ai/caura/compare/backend-v2.35.1...backend-v2.35.2) (2026-08-29)


### Bug Fixes

* **observability:** re-key the REST capability map to real route labels ([#1056](https://github.com/caura-ai/caura/issues/1056)) ([69a32ed](https://github.com/caura-ai/caura/commit/69a32ed10edfaeeb7534eed8d4ca8c6e8a868b09))


### Code Refactoring

* **scripts:** refresh stale integration labels ([#1057](https://github.com/caura-ai/caura/issues/1057)) ([cfab92f](https://github.com/caura-ai/caura/commit/cfab92f0e18697e4544ecec01c5230500dbdd1a2))

## [2.35.1](https://github.com/caura-ai/caura/compare/backend-v2.35.0...backend-v2.35.1) (2026-08-29)


### Bug Fixes

* **observability:** stop logging successful health and version probes ([#1050](https://github.com/caura-ai/caura/issues/1050)) ([9944673](https://github.com/caura-ai/caura/commit/99446734e2f5c6817daba4e296e4b29755aae818))


### Documentation

* **events:** use brand-neutral topic examples ([#1054](https://github.com/caura-ai/caura/issues/1054)) ([d0794c3](https://github.com/caura-ai/caura/commit/d0794c3065bbab4bbf70730ceb57d1c26c09d545))


### Code Refactoring

* **plugin:** clean stale legacy-name prose ([#1051](https://github.com/caura-ai/caura/issues/1051)) ([3c346e6](https://github.com/caura-ai/caura/commit/3c346e6a0b4d03b479c59e9cbb8768c7431a49b5))

## [2.35.0](https://github.com/caura-ai/caura/compare/backend-v2.34.0...backend-v2.35.0) (2026-08-29)


### Features

* **events:** flip the lifecycle family's publishers to the caura twin ([#1038](https://github.com/caura-ai/caura/issues/1038)) ([3c8d93b](https://github.com/caura-ai/caura/commit/3c8d93b0baceb58c81e7626d45c5922725ecca21))
* **serve:** let deployments opt out of uvicorn's per-request access log ([#1037](https://github.com/caura-ai/caura/issues/1037)) ([f53368f](https://github.com/caura-ai/caura/commit/f53368f8f706925de4af77066ebae7fb0d552602))


### Bug Fixes

* **interview:** count the tenants and nodes a sweep silently skipped ([#1036](https://github.com/caura-ai/caura/issues/1036)) ([eccdf0f](https://github.com/caura-ai/caura/commit/eccdf0f88e1db32357972630e4fea15e6903b955))
* **logging:** UVICORN_ACCESS_LOG was inert — enforce it where it's undone ([#1041](https://github.com/caura-ai/caura/issues/1041)) ([32b28e3](https://github.com/caura-ai/caura/commit/32b28e3928a8a59e09a885687637f090ab824267))
* **observability:** label mounted-app traffic instead of "unmatched" ([#1048](https://github.com/caura-ai/caura/issues/1048)) ([14c4b7d](https://github.com/caura-ai/caura/commit/14c4b7d0407643d19c55b478ea946986eaf0f1bd))
* **ratchet:** pass -z when asking git which paths changed ([#1042](https://github.com/caura-ai/caura/issues/1042)) ([2568e30](https://github.com/caura-ai/caura/commit/2568e308732deba1c7be34e7b48cbd95abaf3a67))
* **storage:** accept discrete AlloyDB settings ([#1034](https://github.com/caura-ai/caura/issues/1034)) ([ad333dd](https://github.com/caura-ai/caura/commit/ad333dda2353b7659b4261e55041592e3cfbdfa9))


### Performance

* **logs:** drop the CAURA-132 diagnostics to DEBUG ([#1045](https://github.com/caura-ai/caura/issues/1045)) ([9ca60a5](https://github.com/caura-ai/caura/commit/9ca60a54819257518604c6678bb4a7b46046d089))


### Documentation

* **forge:** correct lifecycle topic name ([#1047](https://github.com/caura-ai/caura/issues/1047)) ([b487a88](https://github.com/caura-ai/caura/commit/b487a88e03df71b271efa64d034d6076082b1a32))


### Code Refactoring

* **events:** remove the unprovisioned Memory.CREATED topic ([#1039](https://github.com/caura-ai/caura/issues/1039)) ([52c484c](https://github.com/caura-ai/caura/commit/52c484cd337aea6c07c337b97e8b31ad2de69684))
* **ratchet:** file permanent names under the floor marker ([#1046](https://github.com/caura-ai/caura/issues/1046)) ([b4e4525](https://github.com/caura-ai/caura/commit/b4e452535144d21dfb8cd6823064958a274cb7b1))

## [2.34.0](https://github.com/caura-ai/caura/compare/backend-v2.33.1...backend-v2.34.0) (2026-08-27)


### Features

* **contradiction:** Path D — basis invalidation in shadow mode (A58) ([#1024](https://github.com/caura-ai/caura/issues/1024)) ([5f6f33c](https://github.com/caura-ai/caura/commit/5f6f33c368e0e9037acd832c4ae02ff29a116082))
* **entities:** write the extraction-derived subject back to the memory row (A63) ([#1020](https://github.com/caura-ai/caura/issues/1020)) ([2ba13be](https://github.com/caura-ai/caura/commit/2ba13bedcea20683b84cbe3962b0c8dbd5824cc9))
* **recall:** premise guard — challenge assumptions the memories refute (A64) ([#1022](https://github.com/caura-ai/caura/issues/1022)) ([59de373](https://github.com/caura-ai/caura/commit/59de373516f1aa7c9394513e36e19b2e4ddaf004))


### Bug Fixes

* **auth:** reject a tenantless enforce_tenant call instead of passing it ([#1018](https://github.com/caura-ai/caura/issues/1018)) ([0f37b8a](https://github.com/caura-ai/caura/commit/0f37b8abbfa114b187df0b6b4a27a6d48d9bf928))
* **contradiction:** updates ARE contradictions — re-cut the temporal gate, let history questions see superseded values (A63) ([#1023](https://github.com/caura-ai/caura/issues/1023)) ([38649e1](https://github.com/caura-ai/caura/commit/38649e17bbc7e6c697265be3e30bb9618c1bbbf3))
* **events:** claim a slot for the broadcast id instead of rolling a random one ([#1006](https://github.com/caura-ai/caura/issues/1006)) ([c799f8f](https://github.com/caura-ai/caura/commit/c799f8f2d6756a5b89b1f5824a8d5879c24b10be))
* **interview:** stop the sweep reporting silent failure as an idle tick ([#1019](https://github.com/caura-ai/caura/issues/1019)) ([4dca006](https://github.com/caura-ai/caura/commit/4dca00679f2dd8a7b6a1d79a4a66bd90d61406e0))
* **llm:** cap complete_json output and surface max-tokens truncation clearly ([#1009](https://github.com/caura-ai/caura/issues/1009)) ([c6a38cb](https://github.com/caura-ai/caura/commit/c6a38cbc4865fb14836b0558b89ab7cadcd6cab2))
* **logging:** route warnings through logging so they stop counting as errors ([#979](https://github.com/caura-ai/caura/issues/979)) ([d5ef60b](https://github.com/caura-ai/caura/commit/d5ef60b11977343a95673168c04fc1d4c4f699cc))
* **ratchet:** count removed exemptions per file, not as a repo-wide net ([#1017](https://github.com/caura-ai/caura/issues/1017)) ([d384154](https://github.com/caura-ai/caura/commit/d3841540f55dcb1cc422c5defe66e3582e8e45f8))
* **settings:** mask api_keys in GET/PUT /settings responses (C36) ([#1010](https://github.com/caura-ai/caura/issues/1010)) ([8ad9c46](https://github.com/caura-ai/caura/commit/8ad9c4641e2999ed9f3683aba071f6c22a906f7b))


### Performance

* **contradiction:** sparse batch-judge verdict schema (E4) ([#1011](https://github.com/caura-ai/caura/issues/1011)) ([e61d999](https://github.com/caura-ai/caura/commit/e61d9993c0b711ee3c1c8ad0982e0cff33ca9fa8))


### Dependencies

* update uvicorn requirement from &lt;1,&gt;=0.37 to &gt;=0.52.4,&lt;1 ([#922](https://github.com/caura-ai/caura/issues/922)) ([d82eebd](https://github.com/caura-ai/caura/commit/d82eebdcaf403f7d645c16434f5a16d6e5aa2c50))


### Documentation

* cite this repo as caura, not its former name ([#1021](https://github.com/caura-ai/caura/issues/1021)) ([2f88344](https://github.com/caura-ai/caura/commit/2f8834471e4797e88d651be8afb2147550cc69c8))
* drop the closed count-endpoint bug response ([#1016](https://github.com/caura-ai/caura/issues/1016)) ([3f6d582](https://github.com/caura-ai/caura/commit/3f6d5822c601bbeeb4fe42a2f6a0df2c0692b52c))
* **rebrand:** two comments that use the old brand as the product's name ([#1015](https://github.com/caura-ai/caura/issues/1015)) ([e836d7b](https://github.com/caura-ai/caura/commit/e836d7b948f69338454059f81daeeb6574cde731))


### Code Refactoring

* **plugin:** rename the default export, reword stale comments ([#1013](https://github.com/caura-ai/caura/issues/1013)) ([b2518e6](https://github.com/caura-ai/caura/commit/b2518e6b45ea91ad49ced72d8f3ccae4c24a73da))

## [2.33.1](https://github.com/caura-ai/caura/compare/backend-v2.33.0...backend-v2.33.1) (2026-08-26)


### Dependencies

* **actions:** bump the actions group across 1 directory with 2 updates ([#923](https://github.com/caura-ai/caura/issues/923)) ([9f615ba](https://github.com/caura-ai/caura/commit/9f615bad761d1284998645a913a85e22762041f4))

## [2.33.0](https://github.com/caura-ai/caura/compare/backend-v2.32.0...backend-v2.33.0) (2026-08-26)


### Features

* **api:** complete the OpenAPI spec — response schemas + servers block (C33) ([#990](https://github.com/caura-ai/caura/issues/990)) ([8af9fc0](https://github.com/caura-ai/caura/commit/8af9fc0c95e2d99cd1504be02eab3eb73fc5722f))
* **ratchet:** a floor mention is not a compat alias — give it its own marker ([#982](https://github.com/caura-ai/caura/issues/982)) ([48162c0](https://github.com/caura-ai/caura/commit/48162c06025fe01c0420386dc2ab34c4aa86f768))


### Bug Fixes

* **api:** /recall and /ingest/commit 500 under headers_enabled=True (D14 follow-up) ([#984](https://github.com/caura-ai/caura/issues/984)) ([9a3147a](https://github.com/caura-ai/caura/commit/9a3147aecbe74028875cf2290c83243657b0093c))
* **api:** admin credential gets 400/explicit-tenant on skills-inbox, not 401 (WT-4) ([#987](https://github.com/caura-ai/caura/issues/987)) ([2d34dad](https://github.com/caura-ai/caura/commit/2d34dadb204fa3d0d7a6a9156550bece1504ab83))
* **api:** every 429 carries Retry-After (D14) ([#976](https://github.com/caura-ai/caura/issues/976)) ([a2cd6e3](https://github.com/caura-ai/caura/commit/a2cd6e30b47c178e3888a255d59c2f51ba25a0c4))
* **api:** PATCH with an explicit null on a NOT NULL field is 400, not 500 ([#996](https://github.com/caura-ai/caura/issues/996)) ([fc1d9e5](https://github.com/caura-ai/caura/commit/fc1d9e561298f4cccfc9f01ca416b5d2aa8758d2))
* **api:** rate-limited routes without a Response param 500 on every call ([#985](https://github.com/caura-ai/caura/issues/985)) ([a2642ce](https://github.com/caura-ai/caura/commit/a2642ce853967b118b1403ad0fe3da41ea81a387))
* **api:** reject unknown fields on write bodies instead of dropping them (SAFE-01) ([#1005](https://github.com/caura-ai/caura/issues/1005)) ([94cd4f1](https://github.com/caura-ai/caura/commit/94cd4f1d5a2fbfb72dea157a49a5212990bdabf7))
* **api:** stm admin credential gets 400/explicit-tenant, not a false 401 (WT-4) ([#1002](https://github.com/caura-ai/caura/issues/1002)) ([36a96b5](https://github.com/caura-ai/caura/commit/36a96b587cedb5c22d4397f720cf753d82e76e50))
* **contradictions:** Path C preflight drops only true name collisions, fails open on canonicalisation splits (WT-3) ([#988](https://github.com/caura-ai/caura/issues/988)) ([44e7ed6](https://github.com/caura-ai/caura/commit/44e7ed6618a5ac13ef01d8a5a5145cb57bb3c14a))
* **core-api:** raise the uvicorn worker healthcheck timeout to 30s ([#999](https://github.com/caura-ai/caura/issues/999)) ([203068e](https://github.com/caura-ai/caura/commit/203068e88963250122b5639569be213392f1e0de))
* **entities:** one subject, one entity — canonical match on resolve + link dedup (WT-2) ([#989](https://github.com/caura-ai/caura/issues/989)) ([71e9981](https://github.com/caura-ai/caura/commit/71e99811d3226acfdcbe135a2ecf030d18700c7c))
* **events:** bound and narrow the broadcast-subscription release ([#997](https://github.com/caura-ai/caura/issues/997)) ([fce51b1](https://github.com/caura-ai/caura/commit/fce51b18aad8f5e76e03fae94d2cfd5b3f5cd871))
* **events:** release ephemeral subscriptions before the slow shutdown steps ([#991](https://github.com/caura-ai/caura/issues/991)) ([5e673ba](https://github.com/caura-ai/caura/commit/5e673ba041d995ab62f8c867ddea320d4f57ac18))
* **keystones:** correct keystone_trust_hint's stored-shape claim ([#1004](https://github.com/caura-ai/caura/issues/1004)) ([92768f4](https://github.com/caura-ai/caura/commit/92768f4459f30a453db8c460f43312c05c3e4cb1))
* **recall:** surface the answer, not the reasoning scaffold (WT-1) ([#986](https://github.com/caura-ai/caura/issues/986)) ([2172114](https://github.com/caura-ai/caura/commit/217211419ba228be1c2487ba1ea53ab5c25c3e90))
* **search:** retrieval contract for genuine contradictions — newer value wins (A34) ([#981](https://github.com/caura-ai/caura/issues/981)) ([7bd79a4](https://github.com/caura-ai/caura/commit/7bd79a46f72654b42d6794cb4fa64cb46fc6c842))
* **worker,storage:** enrichment completion observable in the C25 view (B7) ([#978](https://github.com/caura-ai/caura/issues/978)) ([afa96b7](https://github.com/caura-ai/caura/commit/afa96b715499fa2de7a7f97122e7d368ecb39258))


### Documentation

* align the API docs with tonight's behaviour changes ([#1003](https://github.com/caura-ai/caura/issues/1003)) ([0508d1e](https://github.com/caura-ai/caura/commit/0508d1e0d5ebddbfd000b6f758e16359f85558aa))
* **keystones:** the self-author tier needs an explicit agent_id ([#1001](https://github.com/caura-ai/caura/issues/1001)) ([a79a2ea](https://github.com/caura-ai/caura/commit/a79a2eaa1e0c2855c8650f8c786e949bedb0e4f8))

## [2.32.0](https://github.com/caura-ai/caura/compare/backend-v2.31.0...backend-v2.32.0) (2026-08-25)


### Features

* **api:** envelope convergence — dual-emit items + keystones envelope opt-in (C30) ([#963](https://github.com/caura-ai/caura/issues/963)) ([e51cd9c](https://github.com/caura-ai/caura/commit/e51cd9c437b2d5edfca2bb17d5037838bc9a31b5))
* **api:** MCP/REST search parity per the ratified wire contract (C31) ([#962](https://github.com/caura-ai/caura/issues/962)) ([d9bf825](https://github.com/caura-ai/caura/commit/d9bf825041d3ffa317ae4c47921d0dade2ff6a1c))


### Bug Fixes

* **entities:** make the entities read path work — search filters + relations ([#954](https://github.com/caura-ai/caura/issues/954)) ([d17164f](https://github.com/caura-ai/caura/commit/d17164fd9eec724d64b87cb80fd4523ff193027c))
* **mcp:** stop _with_latency corrupting non-dict JSON payloads ([#959](https://github.com/caura-ai/caura/issues/959)) ([a9258ed](https://github.com/caura-ai/caura/commit/a9258ed2d0eda46c166536f65fbb75252d8e3381))
* **memory:** platform/caller metadata boundary — system_metadata (C25) ([#967](https://github.com/caura-ai/caura/issues/967)) ([fd6b727](https://github.com/caura-ai/caura/commit/fd6b727ff6b60ec356130611fbd762fd1fa16756))
* **ratchet:** exempt generated CHANGELOGs on release-please branches ([#966](https://github.com/caura-ai/caura/issues/966)) ([e244ad7](https://github.com/caura-ai/caura/commit/e244ad77ad97e780d1c343f98de606667777aaaa))
* the four P1 behavior defects from the sunset report ([#964](https://github.com/caura-ai/caura/issues/964)) ([fd756e8](https://github.com/caura-ai/caura/commit/fd756e89f3e960ff94f962947738cc9c79cb616d))


### Documentation

* **clients:** complete python client README API coverage ([#975](https://github.com/caura-ai/caura/issues/975)) ([14645c6](https://github.com/caura-ai/caura/commit/14645c6452bb616c977bab51059779619022e4aa))
* **contributing:** keep the old brand out of commit subjects ([#956](https://github.com/caura-ai/caura/issues/956)) ([5b1ba5c](https://github.com/caura-ai/caura/commit/5b1ba5c233ed084b2ded9355b9d1ed0bace5d5bc))
* **sunset:** give "contract, not convenience" an actual test ([#965](https://github.com/caura-ai/caura/issues/965)) ([37cddce](https://github.com/caura-ai/caura/commit/37cddce1680a3517c83e231ba87654961e5f0814))
* **sunset:** record the broker's cloud host as a sequenced cutover ([#968](https://github.com/caura-ai/caura/issues/968)) ([545cbd1](https://github.com/caura-ai/caura/commit/545cbd133b9f00a5287c4c025b593b936a0b9afe))
* **sunset:** write down the writer side of rule 3 ([#960](https://github.com/caura-ai/caura/issues/960)) ([6175a4d](https://github.com/caura-ai/caura/commit/6175a4d26a4ad7acc38f31712fb3c438595962a1))

## [2.31.0](https://github.com/caura-ai/caura/compare/backend-v2.30.0...backend-v2.31.0) (2026-08-25)


### Features

* **api:** structured errors, safe deletes, and client alias packages ([#950](https://github.com/caura-ai/caura/issues/950)) ([e9ae581](https://github.com/caura-ai/caura/commit/e9ae58141e5c96be6d9146b6dc238bdcde813cab))
* **assets:** the repo's social preview is Caura (Phase C) ([#887](https://github.com/caura-ai/caura/issues/887)) ([54dd6d4](https://github.com/caura-ai/caura/commit/54dd6d4f2075ca428b1f3a5a8c50114351ea4755))
* **events:** bind both topic names so a publisher flip stays lossless ([#911](https://github.com/caura-ai/caura/issues/911)) ([9a8a962](https://github.com/caura-ai/caura/commit/9a8a9627542cc704a1929ad705a7b3b524a9fdf7))
* **llm:** attribute the per-call token log to its service label ([#946](https://github.com/caura-ai/caura/issues/946)) ([6b98ae2](https://github.com/caura-ai/caura/commit/6b98ae28e54dfa50fed3a922076093938d527d3e))
* **search:** wire diagnostic mode end-to-end, expose ranking score + factors ([#952](https://github.com/caura-ai/caura/issues/952)) ([39dea75](https://github.com/caura-ai/caura/commit/39dea75d8072596c7983a394c6a195c83e1a87bc))


### Bug Fixes

* **api:** the OpenAPI titles four services publish used the previous brand name ([#901](https://github.com/caura-ai/caura/issues/901)) ([0ad6311](https://github.com/caura-ai/caura/commit/0ad63113363021808c9c5bcb8c32fb4d35e803e7))
* **apm:** stop Pub/Sub pull timeouts from reporting as error spans ([#949](https://github.com/caura-ai/caura/issues/949)) ([3cc6ea8](https://github.com/caura-ai/caura/commit/3cc6ea8dc15bc28748e9d2a466a67cc101db4561))
* **ci:** pin the plugin's self-migration anchors in the do-not-touch sentinel ([#936](https://github.com/caura-ai/caura/issues/936)) ([bbac414](https://github.com/caura-ai/caura/commit/bbac41464eb6347f38165d24a1be22646ea865a1))
* **events:** refuse a FLIPPED_FAMILIES entry that names no real family ([#914](https://github.com/caura-ai/caura/issues/914)) ([c40a558](https://github.com/caura-ai/caura/commit/c40a558267cad820feff4d19cea4f6cafc39f7d4))
* **events:** refuse to publish a flipped family into a name nothing binds ([#925](https://github.com/caura-ai/caura/issues/925)) ([4162c85](https://github.com/caura-ai/caura/commit/4162c85d71a313c88729c6c2c26ebed33a7bf6a7))
* five rename defects the contextual sweep found ([#927](https://github.com/caura-ai/caura/issues/927)) ([a3c42f6](https://github.com/caura-ai/caura/commit/a3c42f6aca0f7b4540c67c91a9e220d0bd8443f1))
* **images:** stamp the current brand in the published image description ([#934](https://github.com/caura-ai/caura/issues/934)) ([b310136](https://github.com/caura-ai/caura/commit/b310136030ca6d72b024f4e2b170e5ceb8ae0ed7))
* **mcp:** stop the identity surface misdescribing itself ([#951](https://github.com/caura-ai/caura/issues/951)) ([a28938d](https://github.com/caura-ai/caura/commit/a28938d34af3b501ec097dcacadb83f35e307f6f))
* **plugin:** caura_list scope='all' spans fleets instead of narrowing to one ([#904](https://github.com/caura-ai/caura/issues/904)) ([2bdf359](https://github.com/caura-ai/caura/commit/2bdf35933e747cda1f57fb21a30b2d52e8c9b684))
* **plugin:** the strings the plugin emits used the previous brand name ([#902](https://github.com/caura-ai/caura/issues/902)) ([b8450a6](https://github.com/caura-ai/caura/commit/b8450a64c2780206fae5e65d0d40442487e492f0))
* **ratchet:** git chooses which files the exemption report examines, not the tally ([#903](https://github.com/caura-ai/caura/issues/903)) ([c3ec9aa](https://github.com/caura-ai/caura/commit/c3ec9aab1f31ed1ec017629f72a4183853bc413f))
* **ratchet:** report exempt lines this change removed ([#944](https://github.com/caura-ai/caura/issues/944)) ([5b5a8cb](https://github.com/caura-ai/caura/commit/5b5a8cb0cff3b9f9e2e0e93937260d91775a205a))
* **ratchet:** the gate cannot be run on a non-UTF-8 workstation ([#892](https://github.com/caura-ai/caura/issues/892)) ([599b72b](https://github.com/caura-ai/caura/commit/599b72b3ad99f4c25bf527cb577f5535706fd46e))
* **scripts:** the contradiction repros could not read a CAURA_* environment ([#916](https://github.com/caura-ai/caura/issues/916)) ([02ecdbb](https://github.com/caura-ai/caura/commit/02ecdbbc0b31afd50080e15fe0cd75a68661124d))
* stop minting old-brand strings into new installs and registrations ([#928](https://github.com/caura-ai/caura/issues/928)) ([f877e09](https://github.com/caura-ai/caura/commit/f877e098076eae1d570b03a4c5e0c0c01fed1b2b))
* **usage:** bill recalls against the recall counter, flag-gated ([#953](https://github.com/caura-ai/caura/issues/953)) ([c31be9f](https://github.com/caura-ai/caura/commit/c31be9f89ab6a07f09b3f0dc92b24f47d86105fa))


### Performance

* **llm:** log per-call token usage and add contradiction-judge reasoning-effort control ([#940](https://github.com/caura-ai/caura/issues/940)) ([aba1b29](https://github.com/caura-ai/caura/commit/aba1b2986267aaa5a2a7c2171a5a9b14628b07e9))


### Documentation

* archive the live-memory pitch deck to git history (W2) ([#930](https://github.com/caura-ai/caura/issues/930)) ([a09b4ec](https://github.com/caura-ai/caura/commit/a09b4ec8e3d95675aed350adac5cc628d18247d2))
* commit the rebrand sunset plan in-repo ([#932](https://github.com/caura-ai/caura/issues/932)) ([0bc553b](https://github.com/caura-ai/caura/commit/0bc553bd48304caa8db36446008bb2740cfed220))
* fix four old-brand references that name things which do not exist ([#905](https://github.com/caura-ai/caura/issues/905)) ([b49a455](https://github.com/caura-ai/caura/commit/b49a455949c51949829e8db2579b78edf80e9c67))
* **mcp:** scope has no single default, so the SoT descriptions stop naming one ([#910](https://github.com/caura-ai/caura/issues/910)) ([754336e](https://github.com/caura-ai/caura/commit/754336e950573ad08ef5f936f0ec8cf904d3e64c))
* **npm:** make @caura/client the canonical install name ([#943](https://github.com/caura-ai/caura/issues/943)) ([d37c459](https://github.com/caura-ai/caura/commit/d37c4598e3825915034b7ceb3e9ffe51c5092ff2))
* **plugin:** an omitted scope is not scope='agent' on caura_list/caura_stats ([#906](https://github.com/caura-ai/caura/issues/906)) ([41ee5a6](https://github.com/caura-ai/caura/commit/41ee5a685fa62ad02c4fae9562cf8066feb4a1a8))
* point benchmark links at the post's current slug ([#890](https://github.com/caura-ai/caura/issues/890)) ([691659a](https://github.com/caura-ai/caura/commit/691659a6738c9350a9c41c874fe4fb7c953f57cf))
* teach CAURA_INTERVIEWER in the interviewer section ([#909](https://github.com/caura-ai/caura/issues/909)) ([739f1f2](https://github.com/caura-ai/caura/commit/739f1f2977de165b8373c4c4b0bedd8a552dd6e1))
* teach the CAURA_* env names, with one surviving alias table ([#912](https://github.com/caura-ai/caura/issues/912)) ([34ab13e](https://github.com/caura-ai/caura/commit/34ab13e2f6a06f7beb274c0c63901e82eb61a43c))
* teach the CAURA_* names everywhere humans read ([#929](https://github.com/caura-ai/caura/issues/929)) ([815221d](https://github.com/caura-ai/caura/commit/815221de4ac44e1db01e8b4c30b5eb53c1be9743))
* the interviewer CLI ships in caura-client, not the legacy client package ([#907](https://github.com/caura-ai/caura/issues/907)) ([14b7e0c](https://github.com/caura-ai/caura/commit/14b7e0cbcd1257dc1ad24242f14d5ceb58c84088))


### Code Refactoring

* **events:** keep the FLIPPED_FAMILIES check out of the module namespace ([#917](https://github.com/caura-ai/caura/issues/917)) ([a783763](https://github.com/caura-ai/caura/commit/a78376394a25ed88b11cee0cd2a2640611692e23))
* **plugin:** collapse the plugin id to one constant and pin both ends ([#941](https://github.com/caura-ai/caura/issues/941)) ([3e62c74](https://github.com/caura-ai/caura/commit/3e62c749afd8280c6c4911191f1cbfd844baa9f6))
* **scripts:** one alias rule for the repro harnesses, not six copies ([#924](https://github.com/caura-ai/caura/issues/924)) ([f310d43](https://github.com/caura-ai/caura/commit/f310d432afb154d79499219d4152c5a0df607e02))

## [2.30.0](https://github.com/caura-ai/caura/compare/backend-v2.29.0...backend-v2.30.0) (2026-08-23)


### Features

* **env:** read CAURA_* everywhere the old names are read ([#886](https://github.com/caura-ai/caura/issues/886)) ([74b8a07](https://github.com/caura-ai/caura/commit/74b8a07386cbd2338c4816c0a0eeb049c7d2bb6c))
* **installers:** write CAURA_* into new installs ([#895](https://github.com/caura-ai/caura/issues/895)) ([7a091f3](https://github.com/caura-ai/caura/commit/7a091f30a74b6d4c98affc63993724791c5752f4))
* **llm:** give the retry loop a deadline it can actually enforce ([#862](https://github.com/caura-ai/caura/issues/862)) ([b184c28](https://github.com/caura-ai/caura/commit/b184c280491375494c24df995f07cdc1792eeb88))
* **llm:** honour Retry-After, or hand the call to the fallback provider ([#861](https://github.com/caura-ai/caura/issues/861)) ([bdb20a2](https://github.com/caura-ai/caura/commit/bdb20a24d2479b7e7edc04e84e09625fcb71aa3c))
* **storage:** one live memory per (tenant, fleet, agent, content_hash) ([#842](https://github.com/caura-ai/caura/issues/842)) ([f718790](https://github.com/caura-ai/caura/commit/f718790bf6f7751854090b6baa86fe2118ba42d7))


### Bug Fixes

* **api:** the read params the plugin advertises must reach the query ([#846](https://github.com/caura-ai/caura/issues/846)) ([4acc306](https://github.com/caura-ai/caura/commit/4acc306db3e9ff4d2f9c75061719f4f21f724e6e))
* **auto-chunk:** the deferred parent must be completed, not abandoned ([#860](https://github.com/caura-ai/caura/issues/860)) ([384ecd8](https://github.com/caura-ai/caura/commit/384ecd8f80f49ec143c2b854641f9c75db91421a))
* **consumer:** route the embed/enrich back-channel read-backs to the writer ([#838](https://github.com/caura-ai/caura/issues/838)) ([4f95b6d](https://github.com/caura-ai/caura/commit/4f95b6dc5d55cca10ba945cc22441abaf0c5ea69)), closes [#812](https://github.com/caura-ai/caura/issues/812)
* **contradictions:** a detection lock must not outlive the run it guards ([#849](https://github.com/caura-ai/caura/issues/849)) ([3559f82](https://github.com/caura-ai/caura/commit/3559f82348b5231fe3585ea47cef4c66e87ea4aa))
* **crystallizer:** a crashed run must not disable crystallization forever ([#843](https://github.com/caura-ai/caura/issues/843)) ([5c6ddff](https://github.com/caura-ai/caura/commit/5c6ddff7b4a78f24551df2395a34ad1ad28ddd9b))
* **embedding:** a full backend must be told once, not six times ([#854](https://github.com/caura-ai/caura/issues/854)) ([e1732c1](https://github.com/caura-ai/caura/commit/e1732c1f2299d0eb5d11eafeaf1eed62f3e42e0f))
* **embedding:** a gate timeout is capacity, not a provider failure ([#850](https://github.com/caura-ai/caura/issues/850)) ([14e27bf](https://github.com/caura-ai/caura/commit/14e27bf9736c5126a2ebfc162236bc14aab3cf42))
* **embedding:** blank text is a caller error, not a backend outage ([#851](https://github.com/caura-ai/caura/issues/851)) ([70a357f](https://github.com/caura-ai/caura/commit/70a357f7a8def950f504a4067b10932563d459cd))
* **embedding:** the concurrency gate must cover every caller ([#848](https://github.com/caura-ai/caura/issues/848)) ([9bf6243](https://github.com/caura-ai/caura/commit/9bf624303f7389da25919e7748bfc2099dfb632f))
* **gates:** correct a stale summary and two latent bugs in the shared checks ([#889](https://github.com/caura-ai/caura/issues/889)) ([a27ad71](https://github.com/caura-ai/caura/commit/a27ad716c9cdb58c56747d1aec6cc1231e364df0))
* **governance:** a dropped memory must not leave its children behind ([#853](https://github.com/caura-ai/caura/issues/853)) ([1773596](https://github.com/caura-ai/caura/commit/1773596b8715e485a4c0d74478e537983e87fd6d))
* **governance:** the auto-chunk branch must apply the verdict it computes ([#857](https://github.com/caura-ai/caura/issues/857)) ([d111edb](https://github.com/caura-ai/caura/commit/d111edb8e6748263e9750ddf341bdd4187d09282))
* **lifecycle:** a tick broken by a wiring bug must not report success ([#837](https://github.com/caura-ai/caura/issues/837)) ([a1a9bf5](https://github.com/caura-ai/caura/commit/a1a9bf53fd2df27567846738499088206e028bb6)), closes [#818](https://github.com/caura-ai/caura/issues/818)
* **llm:** one attempt must be one request ([#859](https://github.com/caura-ai/caura/issues/859)) ([58e62ae](https://github.com/caura-ai/caura/commit/58e62ae4b995aa0eaee25ea8626a9ec7de3a4cb5))
* **ratchet:** a line moved between two files is not a new name ([#885](https://github.com/caura-ai/caura/issues/885)) ([8034a0d](https://github.com/caura-ai/caura/commit/8034a0d03aa98fc490aea38b25002add3fbbcee3))
* **ratchet:** name the line the change added, and group repeated exemptions ([#888](https://github.com/caura-ai/caura/issues/888)) ([f490c42](https://github.com/caura-ai/caura/commit/f490c4225c8b1724c092bbeee919e661e9cc776b))
* **sdk:** read recall memories from the key the server actually sends ([#835](https://github.com/caura-ai/caura/issues/835)) ([fa91932](https://github.com/caura-ai/caura/commit/fa91932d2f55e0a9e7da4d2089baac0c1d8287a2)), closes [#811](https://github.com/caura-ai/caura/issues/811)
* **sentinel:** a file the gate cannot read exits 2, not a traceback ([#891](https://github.com/caura-ai/caura/issues/891)) ([8089c9d](https://github.com/caura-ai/caura/commit/8089c9d8be1bc1ff66366e1377b4cd2d57703d12))
* **sentinel:** the log message is the first argument, not any of them ([#893](https://github.com/caura-ai/caura/issues/893)) ([609439c](https://github.com/caura-ai/caura/commit/609439c56f56082f2c0c78c9765c345e1a85aee3))
* **storage:** duplicate content hashes must 409, not 500 forever ([#839](https://github.com/caura-ai/caura/issues/839)) ([2dbab05](https://github.com/caura-ai/caura/commit/2dbab0590f9fc2b77ec028cfa7f4fffacfc3fdd3)), closes [#814](https://github.com/caura-ai/caura/issues/814)
* **storage:** org hard-purge must reach every tenant-scoped table ([#844](https://github.com/caura-ai/caura/issues/844)) ([548dcec](https://github.com/caura-ai/caura/commit/548dcec9918ca0649850412a8a9f0e285d2934b1))
* **write:** a committed row must not be abandoned by a failed entity link ([#840](https://github.com/caura-ai/caura/issues/840)) ([bc36e28](https://github.com/caura-ai/caura/commit/bc36e287fc13361e09fd55b21b668a9a9348605d)), closes [#815](https://github.com/caura-ai/caura/issues/815)
* **write:** the server-internal write paths must consult a dedup lookup ([#841](https://github.com/caura-ai/caura/issues/841)) ([1346007](https://github.com/caura-ai/caura/commit/13460074a33d97f01b39d24ca2b5b2475a5a3717))


### Dependencies

* **actions:** bump the actions group across 1 directory with 3 updates ([#867](https://github.com/caura-ai/caura/issues/867)) ([cabb31c](https://github.com/caura-ai/caura/commit/cabb31c485bac8428364708a7df76bae90c4c77b))
* **actions:** bump the actions-majors group across 1 directory with 3 updates ([#790](https://github.com/caura-ai/caura/issues/790)) ([717d1f3](https://github.com/caura-ai/caura/commit/717d1f3a4fa9341725e82d1cc07ac1facc588b57))
* update cachetools requirement from &gt;=7.1.4 to &gt;=7.1.7 ([#741](https://github.com/caura-ai/caura/issues/741)) ([675b0e5](https://github.com/caura-ai/caura/commit/675b0e5af7ffaaa49654a980caec31b5bbf77f00))
* update croniter requirement from &gt;=2.0 to &gt;=6.2.4 ([#636](https://github.com/caura-ai/caura/issues/636)) ([b1657a4](https://github.com/caura-ai/caura/commit/b1657a4f2f60b42df0ff7a0b0f61a9f1a4d8e7bc))
* update redis requirement from &lt;6,&gt;=5.0 to &gt;=8.1.0,&lt;9 ([#742](https://github.com/caura-ai/caura/issues/742)) ([0fbf436](https://github.com/caura-ai/caura/commit/0fbf436ade987abf211bfb33e28a76a645a1896f))
* update requests requirement from &gt;=2.31 to &gt;=2.34.2 ([#637](https://github.com/caura-ai/caura/issues/637)) ([1386980](https://github.com/caura-ai/caura/commit/1386980caa5ea89fd52973c55f3e273cf4cdf7b8))
* update structlog requirement from &lt;26,&gt;=25.4 to &gt;=26.1.0,&lt;27 ([#633](https://github.com/caura-ai/caura/issues/633)) ([b65ecbe](https://github.com/caura-ai/caura/commit/b65ecbe17605f2a80af319028e703e5e36c0ebc8))


### Documentation

* four README references that point at things which do not exist ([#877](https://github.com/caura-ai/caura/issues/877)) ([20a59e0](https://github.com/caura-ai/caura/commit/20a59e0d32bfe1065bffe72e934422b7e87e6688))
* **llm:** say why the Vertex and Gemini SDK imports are deferred, and enforce it ([#864](https://github.com/caura-ai/caura/issues/864)) ([c159bf1](https://github.com/caura-ai/caura/commit/c159bf1d58f1bab564c355e83f9a45cdd7bc6e7c))
* stop promising 'npm install caura' — npm blocks the bare name ([#876](https://github.com/caura-ai/caura/issues/876)) ([1e83e80](https://github.com/caura-ai/caura/commit/1e83e8056c065aa43b051a6c8a4ffa08a7219f18))
* the same broken cd in the setup docs [#877](https://github.com/caura-ai/caura/issues/877) fixes in the README ([#878](https://github.com/caura-ai/caura/issues/878)) ([8d66a9c](https://github.com/caura-ai/caura/commit/8d66a9c458bc01b23a358cc264544821df999b08))
* the two things the README still gets wrong after [#877](https://github.com/caura-ai/caura/issues/877) and [#878](https://github.com/caura-ai/caura/issues/878) ([858db67](https://github.com/caura-ai/caura/commit/858db673265a617ac39a3e3c689d376b20265f1a))
* the two things the README still gets wrong after [#877](https://github.com/caura-ai/caura/issues/877) and [#878](https://github.com/caura-ai/caura/issues/878) ([#879](https://github.com/caura-ai/caura/issues/879)) ([858db67](https://github.com/caura-ai/caura/commit/858db673265a617ac39a3e3c689d376b20265f1a))

## [2.29.0](https://github.com/caura-ai/caura/compare/backend-v2.28.0...backend-v2.29.0) (2026-08-19)


### Features

* **api:** type the memory-get 200 body, so the frozen contract actually pins it ([#778](https://github.com/caura-ai/caura/issues/778)) ([f6e66bc](https://github.com/caura-ai/caura/commit/f6e66bc2bc93827afcbdb34982372ab82a25c490))
* **db:** documents.created_at / updated_at NOT NULL ([#827](https://github.com/caura-ai/caura/issues/827)) ([79ccad8](https://github.com/caura-ai/caura/commit/79ccad843637c3029d3d3f9b0fc3adfdd6d6955a))
* **embeddings:** make stale vectors detectable via embedding provenance ([#786](https://github.com/caura-ai/caura/issues/786)) ([a98fb13](https://github.com/caura-ai/caura/commit/a98fb137d1104847b64c202f21d8a02e8f26a4fe))
* **llm:** say so when the fallback provider tier is skipped ([#805](https://github.com/caura-ai/caura/issues/805)) ([1bba410](https://github.com/caura-ai/caura/commit/1bba4108daa1723f222f9a5e2e322fd030ee2b18))
* **usage:** durable per-tenant counters behind the usage meter ([#828](https://github.com/caura-ai/caura/issues/828)) ([ad55757](https://github.com/caura-ai/caura/commit/ad557578838efe9c9b3d6091d9e7dc8442b15195))
* **usage:** read half of tenant_usage_counters for the platform ([#829](https://github.com/caura-ai/caura/issues/829)) ([39f1f89](https://github.com/caura-ai/caura/commit/39f1f8997792ba032b8d2bf58da276c8afa5e9fd))
* **usage:** route usage metering through a service hook ([#824](https://github.com/caura-ai/caura/issues/824)) ([3beaf71](https://github.com/caura-ai/caura/commit/3beaf7199bff97bd4eef31777e5b0a4a700cc21b))


### Bug Fixes

* **contradiction:** abstain instead of guessing when no LLM answered ([#821](https://github.com/caura-ai/caura/issues/821)) ([3ab567b](https://github.com/caura-ai/caura/commit/3ab567b6c14c2d47864b6e8a9913d238c37af3b7))
* **core-api:** add the missing capability gates on three write routes ([#799](https://github.com/caura-ai/caura/issues/799)) ([e272e17](https://github.com/caura-ai/caura/commit/e272e17879dc71ffe0559a0ecb1453b7467ec2b3))
* **core-api:** apply LLM governance on the inline fast-write path ([#806](https://github.com/caura-ai/caura/issues/806)) ([7fb43d7](https://github.com/caura-ai/caura/commit/7fb43d7d6a701bdfb4fe05e9b373566a76edd4e3))
* **core-api:** bind read-path identity to the authenticated agent ([#801](https://github.com/caura-ai/caura/issues/801)) ([9beab13](https://github.com/caura-ai/caura/commit/9beab138008a489d2ad1475455f85008e372e94b))
* **core-api:** make /stm/promote pay the LTM write gates ([#804](https://github.com/caura-ai/caura/issues/804)) ([db7b297](https://github.com/caura-ai/caura/commit/db7b2976b61050c6bbbd1ccad3064fc74c815ee2))
* **core-api:** require GATEWAY_SHARED_SECRET in production ([#802](https://github.com/caura-ai/caura/issues/802)) ([32143cb](https://github.com/caura-ai/caura/commit/32143cb50b46f606f555750ed5bf36777bbc74dd))
* **documents:** a NULL timestamp must serialise, not 500 the read ([#826](https://github.com/caura-ai/caura/issues/826)) ([8ccc3f3](https://github.com/caura-ai/caura/commit/8ccc3f3c1ce7bd91c9f46cbe8cb55b438e5e2006))
* **embedding:** reserve capacity so write bursts can't starve recall ([#830](https://github.com/caura-ai/caura/issues/830)) ([082864e](https://github.com/caura-ai/caura/commit/082864e5c25cd1a9bd9b63735b03fe339aaa8e29))
* **enrichment:** discard a junk title instead of persisting its repr ([#798](https://github.com/caura-ai/caura/issues/798)) ([2a4bd6f](https://github.com/caura-ai/caura/commit/2a4bd6f04c3327d3cdc570738b5dc3e7754b818e))
* **enrichment:** stop dropping atomic facts when their embedding fails ([#792](https://github.com/caura-ai/caura/issues/792)) ([6fd44af](https://github.com/caura-ai/caura/commit/6fd44afbdd623b80366f910b0e11d86f40bbfe3e))
* **enrichment:** tolerate a junk summary or pii_types ([#795](https://github.com/caura-ai/caura/issues/795)) ([3873b2c](https://github.com/caura-ai/caura/commit/3873b2cd6c16530bc77401b12332f6d526882c52))
* **evolve:** a disabled or failed provider must not fabricate a rule ([#825](https://github.com/caura-ai/caura/issues/825)) ([621cb22](https://github.com/caura-ai/caura/commit/621cb226f108d1182bae8af7995db5a6beb9f027))
* **extraction:** drop malformed items instead of the whole extraction ([#794](https://github.com/caura-ai/caura/issues/794)) ([863ca93](https://github.com/caura-ai/caura/commit/863ca93828899a1dfb4314f53c373b3c97f186ae))
* **extraction:** stop the regex heuristic guessing entity_type=person ([#807](https://github.com/caura-ai/caura/issues/807)) ([acd5c3b](https://github.com/caura-ai/caura/commit/acd5c3b944dd6b6e5434ceac296ec3e739ee8ae6))
* **extraction:** tolerate a null cluster_id instead of losing the whole graph ([#788](https://github.com/caura-ai/caura/issues/788)) ([0861f4f](https://github.com/caura-ai/caura/commit/0861f4fd7a9455f421b22fefcf210580d62a369d))
* **fallbacks:** a no-LLM stand-in must not retire the data it replaces ([#822](https://github.com/caura-ai/caura/issues/822)) ([845cfec](https://github.com/caura-ai/caura/commit/845cfec7790a9fc1d291860d2295d6fb450155d0))
* **forge:** give the cron's poison checker the shape the distill seam calls ([#833](https://github.com/caura-ai/caura/issues/833)) ([057df31](https://github.com/caura-ai/caura/commit/057df3115847f27abbaaac3cf49e4072c16cfd9b)), closes [#818](https://github.com/caura-ai/caura/issues/818)
* **forge:** make a wiring bug fail CI, and stop it reading as storage trouble ([#834](https://github.com/caura-ai/caura/issues/834)) ([a6d5731](https://github.com/caura-ai/caura/commit/a6d57313b2dd8229346a41356738c633cf984c9e)), closes [#818](https://github.com/caura-ai/caura/issues/818)
* **insights:** pin findings to status=active and sweep pending zombies ([#797](https://github.com/caura-ai/caura/issues/797)) ([9af95e1](https://github.com/caura-ai/caura/commit/9af95e1f5e84dd824b6d6633cea07cc6442aacea))
* **recall:** label the no-LLM summary as unsynthesized ([#823](https://github.com/caura-ai/caura/issues/823)) ([7e354e2](https://github.com/caura-ai/caura/commit/7e354e24828f346da751aaaa707cd1bd2ca57b16))
* **search:** stop entity_lookup answering a query it cannot fill ([#832](https://github.com/caura-ai/caura/issues/832)) ([9f97bff](https://github.com/caura-ai/caura/commit/9f97bffb40b9e82eba6f8c05a83132d03b4755b4)), closes [#813](https://github.com/caura-ai/caura/issues/813)


### Documentation

* **core-api:** record the two invariants [#806](https://github.com/caura-ai/caura/issues/806)'s review surfaced ([#810](https://github.com/caura-ai/caura/issues/810)) ([a6c6547](https://github.com/caura-ai/caura/commit/a6c6547a9da2bafcd6b5f80e22c128a776e88b66))
* fix stale brand references in the README and client packages ([#784](https://github.com/caura-ai/caura/issues/784)) ([b002521](https://github.com/caura-ai/caura/commit/b002521237a2247ac7ad316e5210c6da4dd40477))

## [2.28.0](https://github.com/caura-ai/caura/compare/backend-v2.27.0...backend-v2.28.0) (2026-08-13)


### Features

* **bench:** first-stage blend A/B on LoCoMo, and share the harness plumbing ([#714](https://github.com/caura-ai/caura/issues/714)) ([f4280d7](https://github.com/caura-ai/caura/commit/f4280d73774d607aef2c9cc214f78792d0d28df9))
* **bench:** LoCoMo rerank A/B harness ([#712](https://github.com/caura-ai/caura/issues/712)) ([9369e6e](https://github.com/caura-ai/caura/commit/9369e6e8ca9f69a7cc40daf91cb88ad9ce3fa3d4))
* **broker:** gate the four memory operations the broker already calls ([#753](https://github.com/caura-ai/caura/issues/753)) ([c974bb4](https://github.com/caura-ai/caura/commit/c974bb4736b201779650ee37a0ee23a3f172caf4))
* **embeddings:** nightly sweep that re-embeds NULL-embedding rows ([#767](https://github.com/caura-ai/caura/issues/767)) ([780e652](https://github.com/caura-ai/caura/commit/780e652fa0ea24e522c479e1c660672c037f2939))
* **memory:** conflict-record write machinery — storage + resolver (A55 1d) ([#764](https://github.com/caura-ai/caura/issues/764)) ([14f1b2b](https://github.com/caura-ai/caura/commit/14f1b2b90ebab0cc2bcbb51359462ebfb64fcc30))
* **memory:** contradiction classification logic — L1/L2/L3 (A55 1d) ([#759](https://github.com/caura-ai/caura/issues/759)) ([9b9d3ae](https://github.com/caura-ai/caura/commit/9b9d3aea0eb07b23840271c6ac9768f282cb7b56))
* **memory:** contradiction engine seam + arch flag (A55 Phase 1) ([#754](https://github.com/caura-ai/caura/issues/754)) ([541cc05](https://github.com/caura-ai/caura/commit/541cc050d2fc7e3b64c62cb3a29fd50f35642c0b))
* **memory:** unified contradiction-model schema + read serialization (A55) ([#752](https://github.com/caura-ai/caura/issues/752)) ([e601021](https://github.com/caura-ai/caura/commit/e6010219148eb3a12d305c8ee27a795e28737ae9))
* **memory:** wire conflict-record write into the detector, flag-gated (A55 1d) ([#766](https://github.com/caura-ai/caura/issues/766)) ([fab52e4](https://github.com/caura-ai/caura/commit/fab52e4b98a7c18ee98d94f32e8994aa58d752fe))
* **observability:** make the unembedded-row backlog measurable ([#776](https://github.com/caura-ai/caura/issues/776)) ([af9e2fb](https://github.com/caura-ai/caura/commit/af9e2fb7aa3d8f1719893ed51cf0cce3051b5083))
* **search:** index memories.title, at the same weight as content ([#731](https://github.com/caura-ai/caura/issues/731)) ([621afea](https://github.com/caura-ai/caura/commit/621afea7c32e204175a80694de2a536412ce1675))
* **write:** honour per-item write_mode on the bulk path ([#710](https://github.com/caura-ai/caura/issues/710)) ([6ab8f2d](https://github.com/caura-ai/caura/commit/6ab8f2d26dff92227053ec5c4970cfbf6904eb06))


### Bug Fixes

* **capture:** mirror the shared pipeline's diagnostics, effort and decline test ([#755](https://github.com/caura-ai/caura/issues/755)) ([5c0f7f6](https://github.com/caura-ai/caura/commit/5c0f7f6898cddf8760f6a7ac4591ca06e950e7c6))
* **crystallizer:** match the /lifecycle-candidates contract; drop inline remediation ([#765](https://github.com/caura-ai/caura/issues/765)) ([154350b](https://github.com/caura-ai/caura/commit/154350b62ae735e4130c45dbef006d911332566d))
* **crystallizer:** read the embedding-coverage keys the endpoint returns ([#763](https://github.com/caura-ai/caura/issues/763)) ([7219d80](https://github.com/caura-ai/caura/commit/7219d80d0c461daa8d5296e9447585260a04d0af))
* **embedding:** chunk bulk embeds to the backend's batch cap, and report bulk-only outages ([#721](https://github.com/caura-ai/caura/issues/721)) ([d812a9d](https://github.com/caura-ai/caura/commit/d812a9db7903fe531b4d246cda7153b198175315))
* **embedding:** key degraded-provider stats per backend, not per process ([#726](https://github.com/caura-ai/caura/issues/726)) ([048e2e1](https://github.com/caura-ai/caura/commit/048e2e19f6c79f1945fcf4ff2f3889d93be0fa56))
* **embedding:** let bulk callers pass their budget so a slow provider is attributable ([#724](https://github.com/caura-ai/caura/issues/724)) ([052d700](https://github.com/caura-ai/caura/commit/052d700755e97a6012b127a9a0b58216ddfa65c0))
* **embedding:** set per-phase httpx timeouts, matching the LLM client ([#761](https://github.com/caura-ai/caura/issues/761)) ([ef8be4b](https://github.com/caura-ai/caura/commit/ef8be4b2a5fa6a0ba56558e6db70334e7480af6f))
* **events:** declare the embed-backfill subscription in the manifest ([#772](https://github.com/caura-ai/caura/issues/772)) ([c5e0543](https://github.com/caura-ai/caura/commit/c5e0543ea0c7d091525b1c1d352baf5e2e76d3d9))
* **memory:** null the vector when a content-change re-embed fails ([#775](https://github.com/caura-ai/caura/issues/775)) ([4c87f85](https://github.com/caura-ai/caura/commit/4c87f85b15f26fead20ebd7a02985546bdd6d110))
* **memory:** unshadow HTTPException so pipeline failures surface as 500 ([#760](https://github.com/caura-ai/caura/issues/760)) ([077f30a](https://github.com/caura-ai/caura/commit/077f30a42a9e23e268911a1065eb36bf7eb88a03))
* **reports:** anchor working-on lane keywords to word starts ([#773](https://github.com/caura-ai/caura/issues/773)) ([e4a695e](https://github.com/caura-ai/caura/commit/e4a695e68fd24dee2c64b82dd14d6e33aa3cdbde))
* **rerank:** chunk the remote candidate pool so the sidecar's cap can't reject it ([#709](https://github.com/caura-ai/caura/issues/709)) ([c987649](https://github.com/caura-ai/caura/commit/c9876491066c8e7778a93a5b054020331676fc2f))
* **rerank:** distinguish permanent config faults from transient failures ([#708](https://github.com/caura-ai/caura/issues/708)) ([ce3fc51](https://github.com/caura-ai/caura/commit/ce3fc514e4bd5bfffe2536c77dc9faac2fc7a199))
* **search:** declare the scored-search wire contract once, in common/ ([#727](https://github.com/caura-ai/caura/issues/727)) ([6483a39](https://github.com/caura-ai/caura/commit/6483a39a11857d4cae2807d2e8c0644951e69f93))
* **search:** deliver every scoring knob to the SQL on both search paths ([#723](https://github.com/caura-ai/caura/issues/723)) ([9590c4c](https://github.com/caura-ai/caura/commit/9590c4ce826d9c47f31d05953455d6909db79db8))
* **search:** let SEARCH_OVERFETCH_FACTOR reach the SQL LIMIT ([#725](https://github.com/caura-ai/caura/issues/725)) ([f94572a](https://github.com/caura-ai/caura/commit/f94572a2687110c82a43368c92b46ccf68e1b6ec))
* **search:** move 034's backfill out of the startup path ([#732](https://github.com/caura-ai/caura/issues/732)) ([9fe4557](https://github.com/caura-ai/caura/commit/9fe4557c0b138c214936b5d532b3f4350456d4ee))
* **search:** put fts_score on the cosine scale ([#687](https://github.com/caura-ai/caura/issues/687)) ([#722](https://github.com/caura-ai/caura/issues/722)) ([4f0eb2b](https://github.com/caura-ai/caura/commit/4f0eb2b13942206c7baa33d5b3eec256e581f066))
* **search:** reserve candidate and result slots for FTS-only rows ([#687](https://github.com/caura-ai/caura/issues/687)) ([#700](https://github.com/caura-ai/caura/issues/700)) ([4ae972b](https://github.com/caura-ai/caura/commit/4ae972b9e2502e02505e036cf4c6b93e0e7e3079))
* **search:** settle graph_max_hops at 3 across every surface ([#730](https://github.com/caura-ai/caura/issues/730)) ([0f8d4c8](https://github.com/caura-ai/caura/commit/0f8d4c8ae1b3e15add572d92b0888f05063c9f43))
* **search:** ship the 034 backfill inside the image ([#734](https://github.com/caura-ai/caura/issues/734)) ([e78cd29](https://github.com/caura-ai/caura/commit/e78cd293b5ba572c7cea3b0efac49d6a808d8b34))


### Performance

* **contradiction:** batch the Path C entity-aware per-candidate LLM judge (A61) ([#771](https://github.com/caura-ai/caura/issues/771)) ([0e4c9f8](https://github.com/caura-ai/caura/commit/0e4c9f8009a84707aa97f12c280c303493db36fa))
* **contradiction:** batch the semantic per-candidate LLM judge (A61) ([#770](https://github.com/caura-ai/caura/issues/770)) ([86c24c8](https://github.com/caura-ai/caura/commit/86c24c872f63d4e97dbf6a2948b1616ca29830c0))
* **db:** index the FK columns that reference memories.id / entities.id ([#751](https://github.com/caura-ai/caura/issues/751)) ([160f271](https://github.com/caura-ai/caura/commit/160f271ebda845b591c6f993cf5b5de39ddfbb28))


### Dependencies

* **actions:** bump actions/setup-python from 5 to 7 ([#640](https://github.com/caura-ai/caura/issues/640)) ([0dee432](https://github.com/caura-ai/caura/commit/0dee4323ed0ef64c1e9b43e7c4c4825fecc7beaf))
* **actions:** bump googleapis/release-please-action from 4.4.1 to 5.0.0 ([#639](https://github.com/caura-ai/caura/issues/639)) ([93a5bbb](https://github.com/caura-ai/caura/commit/93a5bbb8a9a19c39a0f375a19af4170404b2e30f))
* **actions:** bump the actions group across 1 directory with 3 updates ([#638](https://github.com/caura-ai/caura/issues/638)) ([408f23b](https://github.com/caura-ai/caura/commit/408f23bc3da16b07147fdc720463e1fad14b5a51))
* bump the uv-minor-patch group across 4 directories with 11 updates ([#747](https://github.com/caura-ai/caura/issues/747)) ([a72a5d3](https://github.com/caura-ai/caura/commit/a72a5d3b251735eb2a91c3036577fb80bf5bdcd8))
* **plugin:** bump @types/node from 26.1.1 to 26.2.0 in /plugin in the npm-minor-patch group across 1 directory ([#688](https://github.com/caura-ai/caura/issues/688)) ([a40ca4a](https://github.com/caura-ai/caura/commit/a40ca4ab6b7e8f2b9cf9f9aa7c5e16af0092c232))


### Documentation

* **write:** document embedding_pending and the strong-mode opt-out ([#706](https://github.com/caura-ai/caura/issues/706)) ([187b5b5](https://github.com/caura-ai/caura/commit/187b5b5465d7659624e13f455e662c9fce67c483))


### Code Refactoring

* **search:** derive SearchProfileUpdate from the knob table ([#736](https://github.com/caura-ai/caura/issues/736)) ([a5a55f2](https://github.com/caura-ai/caura/commit/a5a55f2e529c6d1bef682765a3f669e9c20c388b))
* **search:** one knob table instead of four registration points ([#728](https://github.com/caura-ai/caura/issues/728)) ([ae56d08](https://github.com/caura-ai/caura/commit/ae56d08affb7b942e52166752d1e1077fbcc1ef2))
* **search:** one resolver for both search paths, and A47 reaches legacy ([#729](https://github.com/caura-ai/caura/issues/729)) ([724f4e8](https://github.com/caura-ai/caura/commit/724f4e878458e6024d7b061c1f55f959c8278eac))
