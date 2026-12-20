# Provider pricing overrides

Ready-made `--pricing` JSON files matching `PriceBook.from_file()`:

- `bedrock.json` — Amazon Bedrock starting template. Regional and cross-region inference rates can differ from Anthropic's direct list prices; check [AWS Bedrock pricing](https://aws.amazon.com/bedrock/pricing/) and adjust values for your region.
- `vertex.json` — Google Cloud Vertex AI starting template. Check [Vertex AI generative AI pricing](https://cloud.google.com/vertex-ai/generative-ai/pricing) and adjust values for your region.

Usage:

```bash
sidechain --pricing pricing/bedrock.json ...
sidechain --pricing pricing/vertex.json ...
```
