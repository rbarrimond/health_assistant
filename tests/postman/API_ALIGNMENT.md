# API and Postman alignment

The comparison uses [Function bindings](../../function_app.py) and the [host prefix](../../host.json) from `0476afc`. Recheck after route, policy or catalog changes.

| Surface | Coverage |
| --- | --- |
| HTTP bindings | 41 method and path pairs over 38 paths |
| [Semantic contract](../../api_docs/openapi.yaml) | 19 operations, including 18 mapped tools and a health check |
| [Operations contract](../../api_docs/openapi.operations.yaml) | 25 operations, three shared with the semantic contract |
| [Collection](postman_collection.json) | 52 REST examples covering all 41 pairs and five MCP protocol requests |

## Reproduce the comparison

1. Import `function_app.app` in the test environment. For each HTTP trigger from `get_functions()`, record its methods, prefixed route and effective authorization. Exclude timers and queues.
2. Parse and validate both OpenAPI files. Compare the union of method and path pairs with the bindings. Health and both training-state reads occur in both files.
3. Traverse nested Postman folders. Exclude `{{mcp_url}}` from the REST count. Strip the base URL and query, normalize variables, example memory IDs and the numeric lap index to route parameters, then deduplicate by method and path.
4. Verify inherited authentication. Health, the Withings callback and both webhook methods are anonymous. The protected OneDrive callback reserves `code` for OAuth. Use the Function header separately. Test the empty webhook ping independently of a provider notification.
5. Compare semantic operation IDs, argument names and required fields with the connected catalog and the [Terraform map](https://github.com/rbarrimond/azure-infra/blob/main/main.tf). Verify all four preference and observation writes request confirmation.

This is a static coverage check. It cannot prove deployed authorization, consent, stored results, token freshness or the state of a live MCP session. See the [test guide](README.md) before sending any requests.
