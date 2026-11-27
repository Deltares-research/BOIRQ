# BOIRQ MCP Production Deployment Design

## Purpose

This document describes the proposed prototype deployment and possible future production accessibility model for the BOIRQ Model Context Protocol (MCP) service. It is intended to support security, networking, operations, support, and change-management review before any production implementation or wider external access is planned.

BOIRQ provides AI-assisted querying of hydraulic BOI and Hydra-NL data. The MCP service exposes controlled tools and documentation resources to external agent clients. The MCP service itself does not run an LLM; it receives tool calls from an MCP-capable client and returns schema information, domain documentation, location lookup results, or read-only SQL query results.

The current stage is a prototype. The data used by the service belongs to the client and should only be accessed by that client and explicitly approved project/Deltares staff at this stage. No general external access or access by other clients is intended.

## High-Level Architecture

```mermaid
flowchart LR
    User[End user] --> Client[MCP-capable client / agent]
    Client -->|HTTPS MCP requests| Ingress[Traefik ingress]
    Ingress --> Service[Kubernetes service]
    Service --> Pod[BOIRQ MCP container]
    Pod -->|read-only queries| HRD[(HRD SQLite database)]
    Pod -->|read-only queries| BOI[(BOI SQLite database)]
    Pod --> Docs[Bundled schema and domain documentation]
    Pod --> Rag[Optional local FAISS document index]
```

The proposed runtime components are:

| Component | Description |
|---|---|
| MCP client / agent | External or internal client capable of calling MCP tools over HTTPS. Examples may include VS Code, Microsoft 365 Copilot / Copilot Studio, or another approved MCP client. |
| Kubernetes ingress | HTTPS endpoint for `/mcp`, currently modelled with Traefik and certificate management. |
| Kubernetes service | Internal cluster service forwarding traffic to the MCP pod. |
| BOIRQ MCP container | Python container running `python -m src.agent.mcp_server` with Streamable HTTP transport on port 8000. |
| HRD SQLite database | Read-only input database with Hydra-NL simulation tables. |
| BOI SQLite database | Read-only output database with BOI probabilistic result tables. |
| Bundled documentation | Domain knowledge, database schema descriptions, reach codes, place names, and steering prompt exposed as MCP resources. |
| Optional FAISS index | Local vector index for reference-document search, if enabled in the deployed image. |

## Proposed Deployment

The current Kubernetes manifest deploys a single `boirq-mcp` container in the `services` namespace. The container exposes port `8000`, with a Kubernetes service mapping port `80` to the pod, and an ingress route for:

```text
https://<internal-host>/mcp
```

Current deployment characteristics:

| Setting | Proposed value |
|---|---|
| Transport | MCP Streamable HTTP |
| Pod port | `8000` |
| Ingress path | `/mcp` |
| Host | `<internal-host>` for pre-production |
| Replicas | `1` initially |
| Liveness/readiness | TCP probes on the HTTP port |
| Session affinity | `ClientIP` configured on the Kubernetes service |
| Secrets | API key loaded from Kubernetes secret `boirq-mcp-api-key`, key `api-key` |

Production hostname, namespace, ingress class, certificate issuer, DNS target, replica count, backup/restore approach, and support ownership are to be confirmed during change assessment. Until that review is complete, deployment should be treated as a restricted prototype rather than a production service.

## Authentication And Authorization

### API Key

The simple proposed option is API-key authentication. The server requires `BOIRQ_MCP_API_KEY` to be configured. Clients must send the key as a bearer token:

```http
Authorization: Bearer <api-key>
```

The API key should be:

- Generated as a long random secret.
- Stored in a Kubernetes secret or approved secret-management system.
- Distributed only to approved client owners through an approved secret-sharing process.
- Rotated according to ICT policy and immediately rotated after suspected exposure.
- Scoped to this MCP service only.

With API-key authentication, authorization is coarse-grained: possession of the key allows access to the exposed MCP tools and resources. Fine-grained per-user authorization and audit attribution are not available unless implemented by the consuming client or a gateway layer.

### Recommendation

For production or externally accessible deployments, Microsoft Entra ID is preferable where the client platform supports OAuth. API-key authentication can be used for simpler integrations or interim controlled access, but should be paired with network restrictions, approved secret handling, and a key-rotation procedure.

## Systems Involved

| System | Owner / stakeholder | Role | Data handled |
|---|---|---|---|
| BOIRQ MCP service | Project / application owner, to be confirmed | Exposes MCP tools and resources for the client prototype | Database schema, domain docs, query inputs, query results |
| Kubernetes platform | ICT / platform team | Hosts the service | Container logs, health checks, service metadata |
| Ingress / DNS / TLS | ICT / network/platform team | Exposes HTTPS endpoint | Request metadata, TLS termination details |
| Secret store / Kubernetes secret | ICT / platform team, application owner | Stores API key if API-key auth is used | Shared API key |
| MCP client / external agent | Client / client-approved project team, to be confirmed | Calls MCP tools on behalf of approved client users | User questions, generated SQL, tool responses |
| HRD SQLite database | Client / data owner, to be confirmed | Source for HRD query results | Client-owned hydraulic simulation input/result data |
| BOI SQLite database | Client / data owner, to be confirmed | Source for BOI query results | Client-owned BOI probabilistic output data |
| Optional LLM provider used by client | Client owner, to be confirmed | Interprets user questions and decides tool calls | May receive user questions, schema excerpts, tool results depending on client configuration |

## MCP Tools And Resources Exposed

The service exposes the following tool categories:

| MCP surface | Purpose | Data returned |
|---|---|---|
| `get_boirq_instructions` | Returns steering prompt and current instructions version | Prompt text and version hash |
| `get_schema` | Returns live dual HRD/BOI schema and domain notes | Table/column descriptions and domain context |
| `think` | Records or echoes a query plan before SQL execution | Planning text |
| `execute_hrd_sql` | Executes read-only SQL against HRD database | Query result rows as text |
| `execute_boi_sql` | Executes read-only SQL against BOI database | Query result rows as text |
| `find_location` | Resolves chainage, reach, place, or coordinates to known locations | Candidate locations |
| `search_documents` | Searches bundled reference-document index if available | Document excerpts and metadata |
| MCP resources | Expose prompt, schema, domain docs, reach codes, and place names | Static or generated reference content |

SQL execution is implemented through the existing BOIRQ executor tools and is intended to allow read-only `SELECT` queries only. Write operations, schema changes, and database attachment by client-supplied SQL are blocked by the executor layer.

## Data Flows

### Flow 1: Client Discovery And Instruction Loading

1. User opens or uses an approved MCP-capable client.
2. Client connects to the MCP endpoint over HTTPS.
3. Client authenticates using either a bearer API key or Entra access token.
4. Client lists available MCP tools/resources.
5. Client loads `get_boirq_instructions` or the `boirq://prompts/system` resource.

Data exchanged:

| Direction | Data |
|---|---|
| Client to service | HTTPS request metadata, bearer credential |
| Service to client | Tool/resource metadata, BOIRQ prompt text, instructions version |

### Flow 2: Schema And Domain Context Retrieval

1. Client requests schema or documentation resources.
2. MCP service reads bundled documentation and live database schema locally.
3. MCP service returns schema/domain text to the client.

Data exchanged:

| Direction | Data |
|---|---|
| Client to service | Resource/tool request and bearer credential |
| Service to client | Database schema, domain notes, reach codes, place-name mappings |

### Flow 3: Read-Only Database Query

1. End user asks a BOIRQ-related question in the client.
2. Client or client-side agent determines the required MCP tool call.
3. Client sends a SQL query to `execute_hrd_sql` or `execute_boi_sql` over HTTPS.
4. MCP service validates the query as read-only and executes it against the local SQLite database.
5. MCP service returns result rows to the client.
6. Client presents or further processes the result for the end user.

Data exchanged:

| Direction | Data |
|---|---|
| User to client | Natural-language question |
| Client to service | Bearer credential, selected tool name, SQL query, optional instructions version |
| Service to database | Local read-only SQL query |
| Database to service | Matching result rows |
| Service to client | Query result text or validation error |
| Client to user | Final answer and possibly query details |

### Flow 4: Optional Reference Document Search

1. Client calls `search_documents` with a natural-language query.
2. MCP service searches a local FAISS index if bundled and configured.
3. MCP service returns top matching excerpts.

Data exchanged:

| Direction | Data |
|---|---|
| Client to service | Search text and bearer credential |
| Service to client | Document excerpts, source names, headings |

## Data Classification And Content

The underlying HRD and BOI data is client-owned. For the prototype phase, access should be restricted to the client and explicitly approved project/Deltares staff supporting that client. The data should not be made available to other clients, unrelated internal users, public endpoints, or external parties unless the client data owner and ICT explicitly approve that access.

The service may expose:

- Hydraulic model output and input/result data from the HRD and BOI SQLite databases.
- Database schema and domain documentation.
- Reach codes, place-name mappings, coordinates, and location metadata.
- User-provided natural-language questions and generated SQL queries in request logs or client logs, depending on logging configuration.
- API key or bearer tokens in request headers. These must not be logged.

The client data owner should confirm classification, sharing restrictions, and whether any content is confidential, project-restricted, export-controlled, privacy-sensitive, or otherwise restricted.

No personal data is intentionally stored in the BOIRQ databases, but this must be validated by the data owner.

## External Access Requirements

The proposed external access requirements are:

| Requirement | Proposed approach | Status |
|---|---|---|
| Protocol | HTTPS only | Proposed |
| Path | `/mcp` | Proposed |
| Authentication | API key | Proposed |
| Network exposure | Prototype access only for the client and approved support staff; restrict to approved source IP ranges, VPN, private endpoint, or approved ingress where possible | Proposed |
| Logging | Log operational metadata; do not log bearer tokens or secrets | Proposed |
| Key rotation | Required for API-key mode | Proposed |

Expected restrictions to consider:

- Limit access to named consuming systems and approved source networks.
- Limit users to the client and explicitly approved project/Deltares support staff during the prototype.
- Do not onboard other clients or external parties without a separate data-owner and ICT approval.
- Use Entra ID instead of API keys when the client supports OAuth and identity-based access is required.
- If API keys are used, require periodic rotation and immediate revocation capability.
- Disable or restrict verbose request logging that may capture user questions or query results.
- Consider query-result size limits, rate limits, and timeouts to protect service availability.
- Keep SQL execution read-only and validate that non-`SELECT` operations remain blocked.

## Operational Considerations

| Area | Proposed approach / question |
|---|---|
| Availability | Single replica initially; production replica count and horizontal scaling to be confirmed. |
| State | Service uses local bundled SQLite databases and optional local FAISS index. |
| Backups | Source data and generated databases should be backed up by the data owner or build pipeline, not by the stateless pod. |
| Monitoring | Just a prototype for now, as minimal monitoring as possible. |
| Logging | Minimal logging for now, avoiding sensitive information unless explicitly approved. |

## Prototype Boundaries

This deployment is currently a prototype intended to validate the MCP integration and client workflow. It should not be treated as a production service until the Change Manager, ICT, client data owner, and application owner have agreed the required controls.

Prototype boundaries:

- Access only for the client and explicitly approved project/Deltares staff.
- No general public access.
- No access for other clients.
- No onward sharing of client-owned data or query results without client approval.
- API-key use is acceptable only as a controlled prototype mechanism, with the key stored as a secret and shared through an approved process.
- Production-grade monitoring, logging, support model, and access governance are still to be defined.
