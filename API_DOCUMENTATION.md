# API Documentation

Base prefix: `/api` (OpenAPI docs at `/docs` and `/redoc` in development only; disabled in production unless `ENABLE_DOCS_IN_PRODUCTION=true`).

## Authentication & RBAC
When `AUTH_ENABLED=true`, `ENVIRONMENT=production`, or credentials are configured, every `/api/*` endpoint except the three public routes requires `Authorization: Bearer <token>` or `X-API-Key: <key>` (service-to-service, `admin` role).

### RBAC Permission Matrix
| Endpoint Group | `admin` | `operator` | `viewer` | Unauth |
|---|---|---|---|---|
| `GET /api/health`, `GET /api/auth/status`, `POST /api/auth/login` | ✅ | ✅ | ✅ | ✅ |
| `GET /api/auth/me`, `POST /api/auth/logout`, `POST /api/auth/ws-ticket` | ✅ | ✅ | ✅ | `401` |
| All read-only `GET`/`HEAD` endpoints & exports | ✅ | ✅ | ✅ | `401` |
| Camera control (`POST /api/cameras/{id}/start`, `/stop`, `/tracking/reset`) | ✅ | ✅ | `403` | `401` |
| Inference uploads (`POST /api/vision/infer`, `POST /api/ppe/infer`) | ✅ | ✅ | `403` | `401` |
| Incidents (`acknowledge`, `investigate`, `resolve`, `dismiss`), Alerts, Events (`POST`/`PUT`) | ✅ | ✅ | `403` | `401` |
| Config CRUD (`departments`, `zones`, `cameras`, `workers`, `tasks`, `safety-rules`, `activity rules`, `safety-zones` polygons) | ✅ | `403` | `403` | `401` |

## Authentication Endpoints
- `GET /api/auth/status` — `{ auth_required, auth_mode, accounts_configured, token_auth_enabled, api_key_enabled }`
- `POST /api/auth/login` — Body `{ username, password }` → `{ access_token, token_type: "bearer", expires_in, user: { username, role } }` (ignores extra fields; rate-limited)
- `GET /api/auth/me` — Current authenticated principal
- `POST /api/auth/logout` — Stateless sign-out confirmation
- `POST /api/auth/ws-ticket` — Body `{ camera_id, purpose: "ws" | "stream" }` → single-use 30s ticket scoped to `camera_id` and `purpose`

## Streaming & WebSocket
- `WS /api/ws/cameras/{camera_id}?ticket=<one-time-ticket>` — Validates `Origin` against `CORS_ORIGINS` and consumes ticket (or accepts `Authorization`/`X-API-Key` header) before `accept()`; closes with `1008` on failure.
- `GET /api/cameras/{camera_id}/stream?ticket=<one-time-ticket>` — MJPEG stream (short-lived DB existence check only; exits cleanly when session stops).

## Core Route Groups
- **Health:** `GET /api/health`
- **Departments:** `GET/POST /api/departments`, `PUT/DELETE /api/departments/{id}`
- **Facility Zones:** `GET/POST /api/zones`, `PUT/DELETE /api/zones/{id}`
- **Cameras:** `GET/POST /api/cameras`, `PUT/DELETE /api/cameras/{id}`, `POST /api/cameras/{id}/{start,stop,tracking/reset}`, `GET /api/cameras/{id}/{status,tracks,stream}` (`camera_source` sanitized in all responses; `source_override` disabled by default)
- **Vision & PPE:** `GET /api/vision/model-info`, `POST /api/vision/infer`, `GET /api/vision/detections`, `GET /api/ppe/{model-info,health,detections,compliance-events}`, `POST /api/ppe/infer` (`503` when weights unset)
- **Polygon Safety Zones:** `GET/POST /api/safety-zones`, `GET/PUT/DELETE /api/safety-zones/{id}`, `GET /api/safety-zones/{id}/{occupants,history}`, `GET /api/safety-zones/status` (rejects self-intersecting polygons)
- **Activities:** `GET /api/activities/{supported,status,rules,history}`, `PUT /api/activities/rules/{activity_type}` (rejects enabling unsupported models & non-numeric configs)
- **Workers & Tasks:** `GET/POST /api/workers`, `PUT/DELETE /api/workers/{id}`, `GET/POST /api/tasks`, `PUT/DELETE /api/tasks/{id}`
- **Rules & Events:** `GET /api/safety-rules`, `PUT /api/safety-rules/{id}`, `GET /api/ppe-requirements`, `GET/POST /api/events`, `PUT /api/events/{id}` (supports all 5 statuses: `open`, `acknowledged`, `investigating`, `resolved`, `dismissed`)
- **Incidents & Alerts:** `GET /api/incidents`, `GET /api/incidents/statistics`, `GET /api/incidents/{id}`, `POST /api/incidents/{id}/{acknowledge,investigate,resolve,dismiss}`, `GET /api/alerts`, `GET /api/alerts/unread-count`, `POST /api/alerts/{id}/read`, `POST /api/alerts/read-all`, `POST/PUT /api/alerts/{id}/acknowledge`
- **Dashboard:** `GET /api/dashboard/stats` (includes separate `resolved_incidents`, `dismissed_incidents`), `GET /api/dashboard/department-stats` (includes separate `resolved_events`, `dismissed_events`), `GET /api/dashboard/camera-stats`
- **Analytics & Exports:** `GET /api/analytics/{overview,trends,departments,safety-zones,activities,ppe,incidents}`, `GET /api/analytics/export?format={csv|xlsx|pdf}&section={overview|departments|safety-zones|activities|ppe|incidents}&...` (formula-neutralized CSV/XLSX, XML-escaped PDF with 200-row truncation notice)

## Rate Limits (Process-Local, HTTP `429` + `Retry-After`)
- Auth (`/login`, `/ws-ticket`): `10/min`
- Exports (`/analytics/export`): `15/min`
- Camera control (`/start`, `/stop`, `/tracking/reset`): `20/min`
- Camera config (`POST/PUT/DELETE /cameras*`): `30/min`
- Manual event creation (`POST /events`): `60/min`
- **Exempt:** `/api/health`, `/api/cameras/{id}/stream`, WebSockets, `/api/vision/infer`.
