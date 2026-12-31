# Provider pricing overrides

These ready-made files use sidechain's existing `--pricing` option. Values are
USD per million tokens, verified against the linked provider tables on
2026-12-19. They are scoped list-price estimates, not universal provider tariffs.

From a source checkout:

```sh
sidechain audit --pricing pricing/bedrock-us-east-2-standard.json
sidechain check --pricing pricing/vertex-global.json
```

The same option works with `card`. Installed-package users can download the JSON
files from this directory and pass their local paths; the files are not bundled
into the Python package.

## Coverage and sources

Both files cover **Claude Haiku 4.5, Sonnet 4.6 and Opus 4.6** only, with all five
price components specified explicitly. This is deliberately limited coverage,
not a provider-wide model catalogue.

- **Bedrock:** `bedrock-us-east-2-standard.json` is US East (Ohio), Geo and
  In-region Cross-region Inference, Standard context, non-batch pricing from
  [AWS Bedrock pricing](https://aws.amazon.com/bedrock/pricing/).
  Its [first-party regional table](https://c0.b0.p.awsstatic.com/#/apex/a4932e49-01e2-4e6b-9e14-3bb335047353)
  was read with Region = US East (Ohio) and Context length = Standard.
  It is **not** the separate Global Cross-region tariff.
- **Vertex:** `vertex-global.json` uses the **Global** tab, non-batch prices in
  [Google's partner-model pricing](https://cloud.google.com/model-garden/partner-models/pricing).
  It must not be applied as a regional Vertex tariff.

| File / model | Input | Output | Cache read | Write 5m | Write 1h |
| --- | ---: | ---: | ---: | ---: | ---: |
| Bedrock / Haiku 4.5 | 1.1 | 5.5 | 0.11 | 1.375 | 2.2 |
| Bedrock / Sonnet 4.6 | 3.3 | 16.5 | 0.33 | 4.125 | 6.6 |
| Bedrock / Opus 4.6 | 5.5 | 27.5 | 0.55 | 6.875 | 11 |
| Vertex / Haiku 4.5 | 1 | 5 | 0.1 | 1.25 | 2 |
| Vertex / Sonnet 4.6 | 3 | 15 | 0.3 | 3.75 | 6 |
| Vertex / Opus 4.6 | 5 | 25 | 0.5 | 6.25 | 10 |

## Limits

- Use one provider tariff per run. A price from these files applies to
  both regional and global Bedrock IDs, so one override file cannot price mixed
  regional/global histories accurately. Vertex date suffixes and AWS versioned IDs
  are matched to their model. The report says when another model's price is used.
- Overrides **merge** with built-in Anthropic prices. Models absent from these
  files retain built-in/family-fallback pricing, not an unsupported-model error.
  Built-in prices add 10% for most regional Bedrock IDs, but not for regional
  Vertex endpoints. Prices from these files are used without that 10%.
  Filter logs to the covered models before interpreting a result as provider-priced.
- The JSON loader cannot express context-tier thresholds, service tiers, batch
  discounts or provider tool fees. These files do not cover them. In particular,
  Haiku 5.5 is omitted because a flat override would lose its context tier.
  Existing tool-fee assumptions remain unchanged; do not treat them as verified
  provider billing. Taxes, negotiated discounts and currency conversion are excluded.
- The report's built-in pricing date is unchanged; the verification date above
  applies to these override files. Refresh against the linked tables before use.

No savings or invoice reconciliation is claimed from these public list prices.
